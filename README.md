<p align="center">
  <a href="https://jobxray.vercel.app"><img src="docs/assets/banner.png" alt="JobXray: X-ray the job before you apply. Paste the message, the link or a screenshot, and get one of three answers with the evidence behind it." width="100%"></a>
</p>

<p align="center">
  <a href="https://jobxray.vercel.app"><img src="https://img.shields.io/badge/TRY_IT-jobxray.vercel.app-ece43a?style=for-the-badge&labelColor=12131c" alt="Try it at jobxray.vercel.app"></a>
  <a href="https://github.com/gautamhardik/JobXray/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/gautamhardik/JobXray/ci.yml?branch=master&style=for-the-badge&label=CI&labelColor=12131c" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-22804f?style=for-the-badge&labelColor=12131c" alt="MIT licence"></a>
</p>

<p align="center">
  <b><a href="#see-it-work">Demo</a></b> ·
  <b><a href="#three-answers">Answers</a></b> ·
  <b><a href="#how-it-decides">How it decides</a></b> ·
  <b><a href="#how-well-it-works">Results</a></b> ·
  <b><a href="#run-it-yourself">Run it</a></b> ·
  <b><a href="#limits-you-should-know">Limits</a></b>
</p>

A known company, a good stipend, a quick selection. Then one small request: *pay a registration fee.*

Fake job and internship offers work because they look ordinary. JobXray reads what a message claims, checks it against the company's **official website**, and tells you whether to **stop**, **verify first** or **proceed**, quoting the evidence for every finding. It is free and needs no account.

## See it work

<p align="center">
  <img src="docs/assets/demo.gif" alt="A pointer reveals the risky lines of an offer letter like an X-ray, then the built-in example ends in a STOP with quoted evidence" width="100%">
</p>
<p align="center"><sub>Recorded on the live site with its built-in example, slightly sped up. A new check takes about one to two minutes.</sub></p>

## Three answers

<p align="center">
  <img src="docs/assets/verdicts.png" alt="The three answers: Stop, Verify first and Proceed" width="100%">
</p>

| Answer | When you get it |
| :--- | :--- |
| 🟥&nbsp;**Stop** | You are asked for money, a code, a PIN or a password; a link imitates the company; the company's own site contradicts the message; or you are paid for likes and ratings by a company that could not be verified |
| 🟧&nbsp;**Verify&nbsp;first** | None of that was found, but something could not be confirmed. The most common answer, also for genuine jobs |
| 🟩&nbsp;**Proceed** | The official site lists the role, something outside that site supports the company, and nothing in the message needs checking |

**You can paste** a recruiter's message, a link to a job post, or up to three screenshots, in English, Hinglish or Hindi.

## How it decides

<p align="center">
  <img src="docs/assets/how.png" alt="You paste a message. An AI model pulls out claims while plain code scans the wording. The official site is checked. Fixed rules decide." width="100%">
</p>

1. **Two readers.** An AI model extracts claims with exact quotes. Separately, code scans the wording for requests for money, codes, documents and chat apps. Either can raise a concern; neither can cancel the other's.
2. **Quotes are checked.** A claim whose quote is not in the message is dropped. If it was about money or a code, the drop itself blocks a Proceed.
3. **Official means official.** The model may suggest a domain, but code checks the site and asks sources its owner does not control: Wikidata, the domain's age, and a short checked list of large employers. A domain that only the message points to never counts.
4. **Code confirms the role.** The title must really be on an official page or on the company's own jobs platform, at the same level and still open.
5. **Fixed rules decide** ([`status.py`](backend/app/evidence/status.py)). A self-challenge then looks for evidence against the verdict. It can never lower a Stop.

## How well it works

<p align="center">
  <img src="docs/assets/numbers.png" alt="40 of 40 unseen scam messages kept away from Proceed, 0 of 30 genuine messages wrongly stopped, wording in 3 languages" width="100%">
</p>

These numbers are for the **wording scan alone, with no AI model**, on 80 synthetic messages written by someone who had not seen the rules ([`backend/evals`](backend/evals)):

| Wording scan on unseen messages | Result |
| :--- | :--- |
| Scams stopped outright | 32 of 40 |
| Scams kept away from Proceed | **40 of 40** |
| Genuine messages wrongly stopped | **0 of 30** |
| Genuine messages held at "Verify first" by wording | 11 of 30 |

> [!NOTE]
> This is a small test, not a guarantee. The whole system, with the AI model, has only been smoke-tested and **has not been measured yet**. `python -m evals.evaluate` does that, at about 12 messages a day on a free key.

## Limits you should know

> [!IMPORTANT]
> "Verify first" does not mean safe, and JobXray can be wrong in both directions. Never pay or share a code to get a job.

- **Free AI models can be slow, busy or withdrawn.** JobXray tries several in turn. If all are busy, wait a minute and try again.
- **About 12 checks a day** are available on a free OpenRouter account (about 50 requests), shared by everyone using the same server. The built-in example always works.
- **Genuine jobs often end at "Verify first"**, because many companies list jobs in ways an automated reader cannot open.
- **Small and new companies** often cannot be confirmed from outside. That is not a sign of fraud.
- **LinkedIn posts** are read through LinkedIn's public guest pages, only when you paste the link. Check LinkedIn's terms before running a public service.

## Privacy and safety

| | |
| :--- | :--- |
| **Your text** | Aadhaar, PAN, passport and card numbers, codes, passwords and phone numbers are removed first. The rest goes to an AI model through OpenRouter, and free models may keep it |
| **Your screenshots** | On the live site they are sent, as they are, to an AI model that reads the text. When you run JobXray yourself they are read on your own server by default ([RapidOCR](https://github.com/RapidAI/RapidOCR)) and sent nowhere |
| **Your result** | Keeps short quotes (for screenshots and links, also the text that was read). Deleted after 24 hours, or when you press Delete |
| **Logs** | Nothing from a message is logged |

The server connects only to public addresses it has checked, reads a limited number of bytes, honours robots.txt for pages it finds itself, limits how many checks one visitor can start, and asks each browser to solve a small puzzle first.

## Run it yourself

You need Python 3.12+, Node.js 22.6+ and a free [OpenRouter](https://openrouter.ai) key.

**1. The API**

```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt          # macOS/Linux: .venv/bin/python
.venv/Scripts/python -m playwright install chromium-headless-shell   # optional: careers pages that need JavaScript
cp .env.example .env                                                 # then add OPENROUTER_API_KEY
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

**2. The site**

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000. Or, with Docker and `backend/.env` in place: `docker compose up --build`.

<details>
<summary><b>Settings for a public site</b></summary>

All are optional except the key, and listed in [`backend/.env.example`](backend/.env.example).

| Setting | Where | Why |
| :--- | :--- | :--- |
| `OPENROUTER_API_KEY` | backend | The AI model |
| `FRONTEND_ORIGINS` | backend | The page's exact address, so the browser may call the API |
| `TRUSTED_PROXIES` | backend | Usually `1` behind a host's proxy; without it all visitors share one limit |
| `DATABASE_URL` | backend | PostgreSQL (such as Neon), if the host's disk is wiped on restart |
| `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SITE_URL` | frontend, at build time | The API's and the page's addresses. Redeploy after changing them |
| `NEXT_PUBLIC_SCREENSHOT_READER` | frontend, at build time | `model` makes the privacy page say that screenshots are sent to the model |

</details>

<details>
<summary><b>Deploying on Vercel, as the live site does</b></summary>

- **API:** in `backend`, `python -m scripts.vercel_bundle` builds `backend/.vercel-api/` without the page browser and the local screenshot reader. Then `vercel deploy --prod --cwd backend/.vercel-api` publishes it.
- **Site:** set the project's Root Directory to `frontend`, or deploy from that folder.
- **What differs there:** the request that starts a check stays open until the check ends (`HOLD_REQUEST`), a vision model reads screenshots, and pages that need JavaScript are not rendered. `DATABASE_URL` must point at PostgreSQL, because each copy of the function has its own disk.

On any other host, the backend needs a process that keeps running for a few minutes. The image listens on port 7860 unless `PORT` is set.

</details>

<details>
<summary><b>Tests and checks</b></summary>

```bash
cd backend  && .venv/Scripts/python -m pytest -n 4 && .venv/Scripts/python -m ruff check . && .venv/Scripts/python -m evals.score_scan
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

Tests run offline: the model, the web and outside lookups are replaced by doubles. CI also checks the PostgreSQL store, known vulnerabilities and both Docker images.

</details>

## Under the hood

| Part | Built with |
| :--- | :--- |
| **Site** ([`frontend`](frontend)) | Next.js, React, TypeScript, and a 3D offer letter on [three.js](https://threejs.org) whose shaders and textures are [written for this project](frontend/components/scene) |
| **API** ([`backend`](backend)) | FastAPI, SQLAlchemy, curl_cffi, lxml, tldextract, Playwright, RapidOCR |
| **Outside sources** | OpenRouter models, Wikidata, domain registration records, and optionally SerpAPI |

```text
backend/app/input           reads text, links and screenshots
backend/app/investigation   the steps of a check
backend/app/evidence        wording scan, quotes, look-alike links and the rules that decide
backend/app/web             safe fetching, official sites and job platforms
backend/evals               the test messages and the scoring
frontend/components/scene   the X-ray letter
```

No fonts or scripts are loaded from other sites. The test messages follow patterns described by the [FTC](https://consumer.ftc.gov/node/331470) and [CyberPeace](https://cyberpeace.org/resources/blogs/internship-scams-exposing-financial-frauds-targeting-students).

Built for Devpost's *Build With AI: Basics* hackathon with the Devpost Learn skill pack. The original planning documents are in [`devpost/`](devpost/) and describe the first version.

---

<p align="center">
  <b>Before you pay. Before you share. <a href="https://jobxray.vercel.app">X-ray it.</a></b><br>
  <sub>Free and non-commercial · <a href="LICENSE">MIT licence</a> · <a href="https://github.com/gautamhardik/JobXray/issues">Report a wrong result</a></sub>
</p>
