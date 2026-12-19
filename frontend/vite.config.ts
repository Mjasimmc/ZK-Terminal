import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'

export default defineConfig(({ command, isPreview }) => {
  if (command !== 'serve' || isPreview) return {}
  const root = fileURLToPath(new URL('../', import.meta.url))
  const python = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
  const origin = execFileSync(root + python, ['-B', 'run.py', '--api-origin'], {
    cwd: root, encoding: 'utf8', windowsHide: true,
  }).trim()
  return {
    server: {
      host: '127.0.0.1',
      proxy: { '/api': origin },
    },
  }
})
