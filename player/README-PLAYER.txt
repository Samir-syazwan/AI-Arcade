AI ARCADE - PLAYER BUILD
========================

Three AI games behind one sign-in: Midnight Mansion (murder mystery), Fridge Wars (cooking
show) and Quiz Showdown (quiz). Nothing else to install: Python and Node.js are inside this folder.

START
  Windows: double-click AI-Arcade.exe (the one with the joystick icon). Unpack the whole
           zip first (right-click > Extract All...): it does not run from inside the zip.
           AI-Arcade.cmd does the same thing, if you prefer it.
  Linux:   ./ai-arcade
The first start also adds "AI Arcade" to your Start menu (Windows) or applications
menu (Linux), so afterwards you can open it from there. (--no-menu skips this.)

The first start opens a setup page in your browser:
  * Practice model: free, no key, fixed answers. Good for trying the games.
  * Your own model: choose the service (OpenAI, Anthropic, Gemini, Groq, Mistral, DeepSeek,
    OpenRouter, Ollama, or another OpenAI-compatible server), the model name and the API key
    (Ollama on this computer needs none). "Test key" checks the key
    without spending tokens. Every game action then makes paid calls on your account. Built-in
    caps limit each game.
  * Email (optional): an SMTP server and an app password, for "Forgot password" mails. Without
    email, password recovery is switched off.
Your key and app password are saved encrypted for your user account (Windows) or in a file
only you can read (Linux).

Then the arcade opens at http://127.0.0.1:3100 (or the next free port). Create an account and play.
Close the AI Arcade window (or press Ctrl+C) to stop everything.

CHANGE SETTINGS
  Windows: AI-Arcade.exe --setup        Linux: ./ai-arcade --setup

YOUR DATA
  Windows: %LOCALAPPDATA%\AIArcade      Linux: ~/.local/share/ai-arcade
Accounts, games, leaderboards, settings and logs live there, not in this folder. To update,
replace this folder with the new version: your data stays. To remove everything, delete both.

TROUBLESHOOTING
  * "Could not start ... see logs": open the logs folder inside your data folder (<service>.console.log).
  * The browser did not open: copy the address printed in the window.
  * Port 3100 busy: the arcade picks another port and prints it.
  * Key rejected: run --setup and check the key, model name and base URL.
