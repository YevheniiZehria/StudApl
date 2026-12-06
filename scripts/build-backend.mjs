import { run, venvBin } from './venv.mjs'

run(venvBin('pyinstaller'), ['backend.spec', '--noconfirm', '--clean'])
