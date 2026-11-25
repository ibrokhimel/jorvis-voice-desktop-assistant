import { contextBridge, ipcRenderer, webUtils } from 'electron'

type Off = () => void

function on(channel: string, cb: (...args: any[]) => void): Off {
  const fn = (_e: unknown, ...args: any[]): void => cb(...args)
  ipcRenderer.on(channel, fn)
  return () => ipcRenderer.removeListener(channel, fn)
}

const api = {
  onPtt: (cb: (down: boolean) => void): Off => on('ptt', cb),
  onEscape: (cb: () => void): Off => on('escape', cb),
  onSummon: (cb: () => void): Off => on('summon', cb),
  onSettings: (cb: (s: IslandSettings) => void): Off => on('settings', cb),
  getSettings: (): Promise<IslandSettings> => ipcRenderer.invoke('settings:get'),
  setIslandRect: (r: { x: number; y: number; width: number; height: number }): void =>
    ipcRenderer.send('island-rect', r),
  setStatus: (text: string): void => ipcRenderer.send('status', text),
  setDragging: (on: boolean): void => ipcRenderer.send('dragging', on),
  // the panel's text field needs the keyboard; the island is not focusable otherwise
  setFocusable: (on: boolean): void => ipcRenderer.send('focusable', on),
  setYolo: (on: boolean): void => ipcRenderer.send('yolo:set', on),
  setMic: (id: string): void => ipcRenderer.send('mic:set', id),
  pathForFile: (f: File): string => webUtils.getPathForFile(f),
  onPointerOut: (cb: () => void): Off => on('pointer-out', cb),
  setMics: (list: { id: string; label: string }[]): void => ipcRenderer.send('mics', list),
  // Sandboxed preloads have no process.env, so the main process tells us the port.
  backendUrl: `ws://127.0.0.1:${ipcRenderer.sendSync('config:port') as number}`
}

export interface IslandSettings {
  hotkey: string
  hotkeyLabel: string
  sounds: boolean
  mic: string // input deviceId, '' = Windows default
  yolo: boolean
}

export type JorvisApi = typeof api

contextBridge.exposeInMainWorld('jorvis', api)
