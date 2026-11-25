import { createRoot } from 'react-dom/client'
import { App } from './App'
import { controller } from './controller'
import './styles.css'

createRoot(document.getElementById('root')!).render(<App />)
void controller.start()
