/**
 * Jorvis main process: island window, tray, global push-to-talk hook, backend supervisor.
 */
import { app, BrowserWindow, ipcMain, Menu, screen, session, shell, Tray } from 'electron'
import { spawn, type ChildProcess } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, writeFileSync, createWriteStream } from 'node:fs'
import { join, resolve } from 'node:path'
import { uIOhook, UiohookKey } from 'uiohook-napi'
import { makeTrayIcon } from './icon'

const TASK_ROOT = resolve(__dirname, '../../..') // app/out/main -> task root
const BACKEND_DIR = join(TASK_ROOT, 'backend')
const LOG_DIR = join(TASK_ROOT, 'logs')
if (!existsSync(LOG_DIR)) mkdirSync(LOG_DIR, { recursive: true })
const mainLog = createWriteStream(join(LOG_DIR, 'main.log'), { flags: 'a' })
const log = (msg: string): void => {
  mainLog.write(`${new Date().toISOString()} ${msg}
`)
}
const WIN_W = 620
const WIN_H = 560

// ---------------------------------------------------------------- settings
// `ctrl: true` = hold Ctrl together with the key (e.g. Ctrl+Space); works on keyboards without Right Alt.
const HOTKEYS: Record<string, { code: number; label: string; ctrl?: boolean }> = {
  CtrlSpace: { code: UiohookKey.Space, label: 'Ctrl+Space', ctrl: true },
  AltRight: { code: UiohookKey.AltRight, label: 'Right Alt' },
  CtrlRight: { code: UiohookKey.CtrlRight, label: 'Right Ctrl' },
  F8: { code: UiohookKey.F8, label: 'F8' },
  F9: { code: UiohookKey.F9, label: 'F9' },
  Insert: { code: UiohookKey.Insert, label: 'Insert' },
  ScrollLock: { code: UiohookKey.ScrollLock, label: 'Scroll Lock' }
}

interface Settings {
  hotkey: keyof typeof HOTKEYS
  sounds: boolean
  mic: string // input deviceId chosen in the tray, '' = Windows default
  yolo: boolean // skip confirmations (off by default)
}

const settingsPath = (): string => join(app.getPath('userData'), 'settings.json')
let settings: Settings = { hotkey: 'CtrlSpace', sounds: true, mic: '', yolo: false }
let mics: { id: string; label: string }[] = [] // reported by the renderer

function loadSettings(): void {
  try {
    settings = { ...settings, ...JSON.parse(readFileSync(settingsPath(), 'utf-8')) }
    if (!(settings.hotkey in HOTKEYS)) settings.hotkey = 'CtrlSpace'
  } catch {
    /* first run: defaults */
  }
}

function saveSettings(): void {
  try {
    writeFileSync(settingsPath(), JSON.stringify(settings, null, 2))
  } catch (e) {
    console.error('could not save settings', e)
  }
  pushSettings()
  buildTray()
}

const publicSettings = (): object => ({ ...settings, hotkeyLabel: HOTKEYS[settings.hotkey].label })

// ---------------------------------------------------------------- window
let win: BrowserWindow | null = null

function createWindow(): void {
  const { bounds } = screen.getPrimaryDisplay() // full screen, so the island touches the very top edge
  win = new BrowserWindow({
    width: WIN_W,
    height: WIN_H,
    x: Math.round(bounds.x + (bounds.width - WIN_W) / 2),
    y: bounds.y,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    skipTaskbar: true,
    hasShadow: false,
    focusable: false, // never steal focus from the app the user is working in
    alwaysOnTop: true,
    title: 'Jorvis',
    show: false,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      backgroundThrottling: false
    }
  })
  win.setAlwaysOnTop(true, 'screen-saver')
  win.setVisibleOnAllWorkspaces(true)
  // Click-through everywhere except over the island (renderer toggles this).
  win.setIgnoreMouseEvents(true, { forward: true })
  win.once('ready-to-show', () => win?.showInactive())
  win.on('closed', () => log('island window closed'))
  log(`app started pid=${process.pid}`)

  // JORVIS_UI_DEMO=1 cycles through every island state with sample content (no backend needed).
  const hash = process.env.JORVIS_UI_DEMO === '1' ? 'demo' : process.env.JORVIS_UI_DEMO === 'panel' ? 'demopanel' : undefined
  if (process.env.ELECTRON_RENDERER_URL) win.loadURL(process.env.ELECTRON_RENDERER_URL + (hash ? `#${hash}` : ''))
  else win.loadFile(join(__dirname, '../renderer/index.html'), { hash })

  win.webContents.on('did-finish-load', pushSettings)
  // Renderer console + preload errors go to logs/renderer.log (the island has no visible devtools).
  const logDir = join(TASK_ROOT, 'logs')
  if (!existsSync(logDir)) mkdirSync(logDir, { recursive: true })
  const rlog = createWriteStream(join(logDir, 'renderer.log'), { flags: 'a' })
  win.webContents.on('console-message', (e) => {
    rlog.write(`${new Date().toISOString()} [${e.level}] ${e.message} (${e.sourceId}:${e.lineNumber})\n`)
  })
  win.webContents.on('preload-error', (_e, path, err) => rlog.write(`PRELOAD ERROR ${path}: ${err.stack}\n`))
  win.webContents.on('render-process-gone', (_e, d) => rlog.write(`RENDERER GONE ${JSON.stringify(d)}\n`))
  if (process.env.JORVIS_DEVTOOLS) win.webContents.openDevTools({ mode: 'detach' })
}

function send(channel: string, ...args: unknown[]): void {
  if (win && !win.isDestroyed()) win.webContents.send(channel, ...args)
}

function pushSettings(): void {
  send('settings', publicSettings())
}

// Click-through: the window is transparent and mostly empty. The renderer reports the island's
// rectangle; we poll the cursor and only accept mouse input while it is over the island.
// (Forwarded mouseenter events proved unreliable on a non-focusable window.)
let islandRect = { x: 0, y: 0, width: 0, height: 0 }
let interactive = false
let dragging = false // the island is being pulled: keep mouse input until the button is released
ipcMain.on('island-rect', (_e, r: typeof islandRect) => {
  islandRect = r
})
ipcMain.on('dragging', (_e, on: boolean) => {
  dragging = on
})
function startHoverPoll(): void {
  setInterval(() => {
    if (!win || win.isDestroyed()) return
    const p = screen.getCursorScreenPoint()
    const b = win.getBounds()
    const pad = 4
    const inside =
      dragging ||
      (p.x >= b.x + islandRect.x - pad &&
      p.x <= b.x + islandRect.x + islandRect.width + pad &&
      p.y >= b.y + islandRect.y - pad &&
      p.y <= b.y + islandRect.y + islandRect.height + pad)
    if (inside !== interactive) {
      interactive = inside
      win.setIgnoreMouseEvents(!inside, { forward: true })
      if (!inside) send('pointer-out') // the page gets no mouseleave while click-through: tell it, so hover text never sticks
    }
  }, 40)
}
ipcMain.on('status', (_e, text: string) => {
  status = text
  tray?.setToolTip(`Jorvis — ${text}`)
})
ipcMain.handle('settings:get', () => publicSettings())
ipcMain.on('focusable', (_e, on: boolean) => {
  if (!win || win.isDestroyed()) return
  if (on) {
    win.setFocusable(true)
    win.focus()
  } else {
    win.blur()
    win.setFocusable(false)
  }
})
ipcMain.on('yolo:set', (_e, on: boolean) => {
  settings.yolo = !!on
  log(`[yolo] ${on ? 'on' : 'off'} (panel)`)
  saveSettings()
})
ipcMain.on('mic:set', (_e, id: string) => {
  settings.mic = id
  log(`[mic] selected ${id || 'default'} (panel)`)
  saveSettings()
})
ipcMain.on('mics', (_e, list: typeof mics) => {
  mics = list
  log(`[mic] inputs: ${list.map((m) => m.label).join(' | ') || 'none'}`)
  buildTray()
})
ipcMain.on('config:port', (e) => {
  e.returnValue = Number(process.env.JORVIS_PORT ?? 8765)
})
ipcMain.on('open:logs', () => shell.openPath(join(TASK_ROOT, 'logs')))

// ---------------------------------------------------------------- push-to-talk hook
let pttDown = false

function startKeyHook(): void {
  const isCtrl = (code: number): boolean => code === UiohookKey.Ctrl || code === UiohookKey.CtrlRight
  uIOhook.on('keydown', (e) => {
    const hk = HOTKEYS[settings.hotkey]
    if (e.keycode === hk.code && (!hk.ctrl || e.ctrlKey)) {
      if (!pttDown) {
        pttDown = true // ignore auto-repeat while held
        log(`[ptt] down (key ${e.keycode})`)
        send('ptt', true)
      }
    } else if (e.keycode === UiohookKey.Escape) {
      send('escape')
    }
  })
  uIOhook.on('keyup', (e) => {
    const hk = HOTKEYS[settings.hotkey]
    // For combos, releasing either key ends the turn.
    if (pttDown && (e.keycode === hk.code || (hk.ctrl && isCtrl(e.keycode)))) {
      pttDown = false
      log(`[ptt] up (key ${e.keycode})`)
      send('ptt', false)
    } else if (pttDown) {
      log(`[ptt] ignored keyup ${e.keycode}`)
    }
  })
  uIOhook.start()
}

// ---------------------------------------------------------------- tray
let tray: Tray | null = null
let status = 'starting'

function buildTray(): void {
  if (!tray) {
    tray = new Tray(makeTrayIcon())
    tray.on('click', () => send('summon'))
  }
  tray.setToolTip(`Jorvis — ${status}`)
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: `Jorvis — hold ${HOTKEYS[settings.hotkey].label} to talk`, enabled: false },
      { type: 'separator' },
      {
        label: 'Push-to-talk key',
        submenu: Object.entries(HOTKEYS).map(([id, k]) => ({
          label: k.label,
          type: 'radio' as const,
          checked: settings.hotkey === id,
          click: () => {
            settings.hotkey = id as Settings['hotkey']
            saveSettings()
          }
        }))
      },
      {
        label: 'Microphone',
        submenu: [{ id: '', label: 'Windows default' }, ...mics].map((m) => ({
          label: m.label,
          type: 'radio' as const,
          checked: settings.mic === m.id || (m.id === '' && !mics.some((x) => x.id === settings.mic)),
          click: () => {
            settings.mic = m.id
            log(`[mic] selected ${m.label}`)
            saveSettings()
          }
        }))
      },
      {
        label: 'YOLO mode (skip confirmations)',
        type: 'checkbox',
        checked: settings.yolo,
        click: (item) => {
          settings.yolo = item.checked
          log(`[yolo] ${item.checked ? 'on' : 'off'}`)
          saveSettings()
        }
      },
      {
        label: 'Sound cues',
        type: 'checkbox',
        checked: settings.sounds,
        click: (item) => {
          settings.sounds = item.checked
          saveSettings()
        }
      },
      { type: 'separator' },
      { label: 'Open sample files', click: () => shell.openPath(join(TASK_ROOT, 'demo', 'sample-files')) },
      { label: 'Open logs', click: () => shell.openPath(join(TASK_ROOT, 'logs')) },
      { label: 'Restart assistant backend', click: () => restartBackend() },
      { label: 'Reload island', click: () => win?.reload() },
      { type: 'separator' },
      { label: 'Quit Jorvis', click: () => app.quit() }
    ])
  )
}

// ---------------------------------------------------------------- backend supervisor
let backend: ChildProcess | null = null
let quitting = false

function startBackend(): void {
  if (process.env.JORVIS_SPAWN_BACKEND === '0') return // backend started by hand (dev)
  const logDir = join(TASK_ROOT, 'logs')
  if (!existsSync(logDir)) mkdirSync(logDir, { recursive: true })
  const out = createWriteStream(join(logDir, 'backend.log'), { flags: 'a' })
  backend = spawn('uv', ['run', '--quiet', 'python', '-m', 'jorvis'], {
    cwd: BACKEND_DIR,
    windowsHide: true,
    env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8', JORVIS_PARENT_PID: String(process.pid) }
  })
  backend.stdout?.pipe(out)
  backend.stderr?.pipe(out)
  backend.on('exit', (code) => {
    backend = null
    if (!quitting) {
      console.error(`backend exited (${code}); restarting in 2 s`)
      setTimeout(startBackend, 2000)
    }
  })
}

function stopBackend(): void {
  if (backend?.pid) {
    // uv spawns python as a child: kill the whole tree.
    spawn('taskkill', ['/pid', String(backend.pid), '/T', '/F'], { windowsHide: true })
  }
  backend = null
}

function restartBackend(): void {
  stopBackend()
  setTimeout(startBackend, 800)
}

// ---------------------------------------------------------------- app lifecycle
// Lifecycle breadcrumbs: if the app ever disappears, logs/main.log says why.
process.on('uncaughtException', (err) => log(`uncaughtException: ${err.stack ?? err}`))
process.on('unhandledRejection', (err) => log(`unhandledRejection: ${String(err)}`))
process.on('exit', (code) => log(`main process exit code=${code}`))
app.on('child-process-gone', (_e, d) => log(`child process gone: ${JSON.stringify(d)}`))
app.on('will-quit', () => log('will-quit'))

// The island is never focused or clicked before Jorvis speaks, so allow audio without a user gesture.
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required')

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.whenReady().then(() => {
    app.setAppUserModelId('dev.jorvis.island')
    // Allow the island to use the microphone.
    session.defaultSession.setPermissionRequestHandler((_wc, permission, cb) => cb(permission === 'media' || permission === 'clipboard-sanitized-write'))
    session.defaultSession.setPermissionCheckHandler((_wc, permission) => permission === 'media' || permission === 'clipboard-sanitized-write')
    loadSettings()
    startBackend()
    createWindow()
    buildTray()
    startKeyHook()
    startHoverPoll()
  })

  app.on('before-quit', () => {
    quitting = true
    uIOhook.stop()
    stopBackend()
  })
  app.on('window-all-closed', () => app.quit())
}
