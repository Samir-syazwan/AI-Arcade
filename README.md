# AI Arcade

Three AI games behind one sign-in:

| Game | What you do | Built with |
|---|---|---|
| **Midnight Mansion** | Question five suspects, search four rooms, read the case files, then accuse the killer | LangChain + LangGraph |
| **Fridge Wars** | Hand over your leftovers and allergies; four AI cooks inspect, cook, check and judge a dish | CrewAI |
| **Quiz Showdown** | Five timed rounds against three AI contestants on a topic you choose | Google ADK |

The model only writes the words. Code holds every secret (the killer, the answer key, the allergy check)
and makes every decision (verdicts, scores, what is served), so no player and no model reply can change a
result. Scores reach the leaderboards only from the game services, never from the page.

There are two builds:

- **Player build:** for people who only want to play. Nothing to install. This section and the next ones cover it.
- **Developer build:** for people who want to change the code. Runs in Docker. See [DEVELOPING.md](DEVELOPING.md)
  and [ARCHITECTURE.md](ARCHITECTURE.md).

---

## 1. Install the player build

> **Status:** published. The [latest release](https://github.com/Samir-syazwan/AI-Arcade/releases/latest) has a
> Windows and a Linux bundle. GitHub Actions built each one on its own system and ran the 12-step bundle self-test
> before attaching it.

1. Open the [Releases page](https://github.com/Samir-syazwan/AI-Arcade/releases/latest) and download the file for
   your system:
   - Windows: `AI-Arcade-windows-x64.zip` (about 520 MB)
   - Linux: `AI-Arcade-linux-x64.tar.gz` (about 630 MB)

   The release page lists a SHA-256 checksum next to each file if you want to check the download.
2. Unpack it anywhere you like (Windows: right-click → **Extract All…**; it does not run from inside the zip), for example `Documents\AI-Arcade` or `~/ai-arcade`.
3. Start it:
   - Windows: double-click **`AI-Arcade.exe`** (the joystick icon). `AI-Arcade.cmd` next to it does the same thing
   - Linux: run `./ai-arcade`
4. From then on, open it from the **Start menu** (Windows: "AI Arcade") or your **applications menu** (Linux,
   under Games). The first start adds that entry for your user only (no admin rights). It always points at the
   folder you started it from, so moving the folder and starting it once again updates it. Add `--no-menu` to
   start without touching the menu.

You do not need Python, Node.js, Docker or a terminal. Python and Node.js come inside the folder.

## 2. First run: the setup page

The first start opens a setup page in your browser. It is served only to this computer and protected by a one-time
link.

| Setting | What to enter |
|---|---|
| **Model** | **Practice model**: free, no key, fixed answers. Good for trying the games. **Your own model**: pick the service (OpenAI, Anthropic, Google Gemini, Groq, Mistral, DeepSeek, OpenRouter, Ollama on your computer, or any other OpenAI-compatible server), then the model name and API key (Ollama needs none). A base URL is only needed for "other" servers or a proxy, and must start with `https://` unless it is on your own computer. Every game action then makes paid calls on your account. Built-in limits cap each game (section 6) |
| **Test key** | Checks the key with the provider's free model list. It spends no tokens, and the key is never shown back |
| **Email (optional)** | An SMTP server, an address and an app password, used only for "Forgot password" mails. Leave it empty and password recovery is switched off: the sign-in page says "Password reset is off" |

The key and app password are stored encrypted for your Windows user account (DPAPI), or on Linux in a file only you
can read. They are never in the install folder or the repository.

Then the arcade opens at `http://127.0.0.1:3100`, or at the next free port, which the window prints. Create an
account (email, username, password typed twice) and pick a game. To stop everything, close the AI Arcade window or
press Ctrl+C in it.

To change settings later, run `AI-Arcade.exe --setup` (Windows) or `./ai-arcade --setup` (Linux).

Your data (accounts, games, leaderboards, settings, logs) lives in `%LOCALAPPDATA%\AIArcade` on Windows or
`~/.local/share/ai-arcade` on Linux, not in the install folder. To update, replace the install folder with the new
version and your data stays. To remove everything, delete both folders and the menu entry (Windows: the
"AI Arcade" shortcut in the Start menu folder; Linux: `~/.local/share/applications/ai-arcade.desktop`).

## 3. How to play

The lobby is a 3D arcade hall. Click a cabinet to fly in. Every 3D action also has a normal button in the side
console, so the games work with a keyboard, with a screen reader, and on computers without 3D graphics. Press **Esc**
or **☰** for the menu: leaderboards, your account, sign out, back to the arcade.

### Midnight Mansion

- Click a suspect (or use the **Question** tab) and ask a question of up to 200 characters. Replies appear word by
  word. You have **12 questions** per case.
- Click a room (or use **Search**) to look for clues. Searching costs no question.
- Use **Files** to search the case files for a topic.
- Under **Accuse** (or on the evidence table), choose the suspect and the weapon. The game asks "Are you sure?" first, then gives the
  verdict.
- Suspects may lie, and a suspect saying "I confess" proves nothing: code compares your accusation with the sealed
  solution.

### Fridge Wars

- Open the fridge and click up to 12 leftovers onto the board, or type them. Put up to 8 allergies on the fridge
  door.
- Click the stove. The crew works through four steps while you watch:
  1. The **inspector** removes anything that is not food and sets your allergens aside.
  2. The **chef** cooks with what is left.
  3. **Code** checks the recipe for every allergen, and the **nutritionist** adds the numbers.
  4. The **critic** scores the dish from 1 to 10.
- A dish scoring **7 or more** is served. A lower score is cooked again, with at most two redos; after that the dish
  is refused. A dish with one of your allergens in it is always refused.
- An allergy the game does not know refuses the order, because safety cannot be checked.

### Quiz Showdown

- Pick a suggested topic, type your own, or press **🎲 Surprise me**. There are **5 rounds**.
- Each round has four options. Answer by clicking a buzzer or pressing 1 to 4 within **30 seconds**. The server keeps
  the time; an answer arriving late scores 0.
- A right answer is worth **10 points**. The Rookie, the Professor and the Joker answer at the same moment you do,
  without seeing the answer key or each other.
- After five rounds the final scoreboard shows the winner.

## 4. Leaderboard rules

Each game has its own board. It shows the top 10 (username and Game ID only) plus your own rank. Players with equal
results share a rank (1, 2, 2, 4).

| Game | Ranked by | Tie-break | Why |
|---|---|---|---|
| Midnight Mansion | Cases solved | Fewest questions used on solved cases | Solving is the goal; solving with fewer questions shows better reasoning |
| Fridge Wars | Points from served dishes (the critic's score) | Fewest redos | Only served dishes count, so a refused or unsafe dish earns nothing; first-time success beats a dish that needed redos |
| Quiz Showdown | Total points | More games finished | Points reward right answers; finishing more games breaks ties without rewarding speed-clicking |

A result is recorded once per game, only by the gateway, only from a game service's own reply. No route accepts a
score from a page.

## 5. Troubleshooting

| Problem | What to do |
|---|---|
| The browser did not open | Copy the address printed in the AI Arcade window into your browser |
| "Could not start … see logs" | Open the `logs` folder inside your data folder and read `<service>.console.log` |
| Port 3100 busy | Nothing to do: the arcade picks the next free port and prints it |
| "Key rejected" or games say the AI is unavailable | Run `--setup`, press **Test key**, and check the key, model name and base URL |
| "Password reset is off" | No email is set up. Run `--setup` and add an SMTP server and app password, or ask for help |
| "Too many attempts. Try again in N seconds" | A safety limit (for example 5 wrong passwords in 15 minutes). Wait for the countdown |
| "The AI is taking longer than usual" | The model is slow. The game waits up to 60 seconds, then shows an error and leaves your game unchanged so you can try again |
| A game says it is unavailable | That one game stopped. The others keep working; restart the arcade |
| Windows SmartScreen warns about the file | The bundle is not code-signed. Choose "More info" → "Run anyway" only if you downloaded it from this repository's Releases page |

## 6. What a game costs

The cost report measures 20 games of each game with fixed scenarios, after one warm-up game that is not counted
(`python report.py --runs 20`, see [PRODUCTION.md](PRODUCTION.md)).

Measured on **4 December 2026** with the real model **gpt-6-luna** at $0.10 input / $0.50 output per million
tokens: 60 counted games, 831 model calls, **0 errors, 0 retries**. Full report:
[reports/cost_report_2026-12-04.md](reports/cost_report_2026-12-04.md) (raw rows in the `.csv`, numbers in
[reports/summary.json](reports/summary.json)).

| Game | Model calls per game | Average cost per game | Most expensive game | Whole game, average (p95) | Player waits per action, p50 (p95) |
|---|---|---|---|---|---|
| Midnight Mansion | 5 | **$0.000388** | $0.000447 | 9.0 s (10.1 s) | 1.5 s (2.5 s) |
| Fridge Wars | 6.55 (max 10, with redos) | **$0.000800** | $0.001298 | 16.7 s (26.1 s) | 18.5 s (26.4 s) for the whole cook |
| Quiz Showdown | 30 | **$0.001196** | $0.001227 | 22.0 s (29.8 s) | 1.5 s (5.6 s) |
| **Average game** | 13.85 | **$0.000795** | | 15.9 s (26.1 s) | 1.6 s (9.0 s) |

**Estimated cost: $0.08 per 100 games, $0.79 per 1,000 games** (an even mix of the three games). The costliest
single step is Fridge Wars' `recipe` (14.4% of all cost: long replies). Quiz Showdown costs the most per game
because each of its 5 rounds makes 6 calls (writer, fact checker, host and three contestants).

**One change, tested by re-running (5 Dec 2026).** Asking the Fridge Wars chef for shorter recipes (at most 6
one-sentence steps) made things worse: the replies were not shorter, but the critic rejected more of them, so
calls per game went from 6.55 to 8.20 and cost per game rose 24% ($0.000800 → $0.000991). The change was reverted.
In Fridge Wars the number of redos drives cost, not reply length. Details:
[reports/variant/cost_report_2026-12-05.md](reports/variant/cost_report_2026-12-05.md).

Every game also has a hard spending cap, so a misbehaving model cannot run up a bill:

| Game | Cap |
|---|---|
| Midnight Mansion | 20,000 tokens and $0.05 per game |
| Fridge Wars | 20 calls, 40,000 tokens and $0.05 per dish |
| Quiz Showdown | 15,000 tokens per round; 60,000 tokens and $0.05 per game |

There is also a limit of 300 model-using actions per player per day.

## 7. Limitations

- **Real-model eval run not done.** The cost report ran on the real model (section 6); the eval gate has only run
  on the practice model (`python evals/run.py --model real --judge` makes paid calls).
- **Player bundles are not code-signed.** Windows SmartScreen may warn on first start (section 5).
- **Player build runs in one process with in-memory rate limits.** That is fine for one person on one computer. The
  developer build uses Redis, shared by all workers.
- **Open quizzes live in memory.** Restarting the quiz service ends quizzes that are still open; finished results are
  already saved. Mystery games survive a restart, and so do finished Fridge Wars dishes.
- **One case, fixed.** Midnight Mansion has one hand-written case.
- **No email verification and no two-step sign-in.** The optional extra from the brief (email verification or TOTP)
  was not built.
- **HTTPS is local only.** The developer build can serve HTTPS with a local certificate
  ([SECURITY.md](SECURITY.md)). The Docker build serves plain HTTP on `127.0.0.1`. The player build serves plain HTTP
  on `127.0.0.1` only, so its traffic never leaves the computer.
- **AI words can be wrong.** A suspect may say something inconsistent, or a recipe may be bland. Code guards the
  results, but it cannot make the writing perfect. Known limits of the harness are listed in [HARNESS.md](HARNESS.md).
- **No hosted monitoring.** Logs, traces and alerts work locally (`scripts/monitor.py`); a hosted dashboard and paging
  are a plan, described in [PRODUCTION.md](PRODUCTION.md).

## Documents

| File | What is in it |
|---|---|
| [DEVELOPING.md](DEVELOPING.md) | Set up, start, test and stop the developer build; folder map; adding a game; collaboration rules |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Diagram, services, database, endpoints, the path of one click, sign-in and rate-limit flows, failure handling |
| [HARNESS.md](HARNESS.md) | The AI harness for each game, defensive tests, one attack per game with before and after |
| [SECURITY.md](SECURITY.md) | Passwords, JWT, HTTPS, audits, transport evidence, response scan |
| [PRODUCTION.md](PRODUCTION.md) | Evaluations, monitoring, logging rules, alerts, cost controls, traces, releases |
| [TASKS.md](TASKS.md) | Every requirement with its status and test status |
| [evals/README.md](evals/README.md) | The evaluation harness and its thresholds |
| [player/README-PLAYER.txt](player/README-PLAYER.txt) | The short guide shipped inside the player build |
