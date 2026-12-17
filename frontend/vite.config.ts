import { cpSync } from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  build: { emptyOutDir: false },
  plugins: [react(), {
    name: "local-monaco",
    buildStart() {
      cpSync("node_modules/monaco-editor/min/vs", "public/monaco/vs", { recursive: true })
    }
  }],
})
