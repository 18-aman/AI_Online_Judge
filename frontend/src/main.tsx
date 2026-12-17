import React from 'react'
import { loader } from '@monaco-editor/react'
loader.config({ paths: { vs: '/monaco/vs' } })
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import './index.css'

ReactDOM.createRoot(document.getElementById('app')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
