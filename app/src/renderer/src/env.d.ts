import type { JorvisApi } from '../../preload/index'

declare global {
  interface Window {
    jorvis: JorvisApi
  }
}
export {}
