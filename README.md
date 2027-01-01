# Undertrial bail screener

Finds people in Indian jails who are awaiting trial and may already qualify for release, shows the working, and drafts the application for a lawyer.

India held 371,440 undertrial prisoners at the end of 2024. That year jails identified 968 as eligible under the law that frees long-held undertrials, and superintendents moved 467 applications ([Prison Statistics India 2024, Table 7.4](https://www.ncrb.mha.gov.in/uploads/files/PSI-2024ason26022026.pdf)).

**This is a screening aid, not legal advice.** It never says a person is ineligible. A lawyer checks every flag, and the court decides. The rules have not yet been reviewed by a lawyer.

## Run it

Needs Python 3.10 or later.

```
pip install -r requirements.txt
python -m screener
```

Your browser opens the app. Search for a person or case, browse recent cases by state, add a document, or import a jail register as CSV (`samples/register.csv` shows the columns). To screen a register without the app:

```
python -m screener samples/register.csv > worklist.csv
```

## Searching public records

| Source | How |
|---|---|
| High Court and Supreme Court judgment records ([High Court](https://registry.opendata.aws/indian-high-court-judgments/) and [Supreme Court](https://registry.opendata.aws/indian-supreme-court-judgments/) open data by Dattam Labs, CC-BY-4.0) | Searched by name, case number or CNR. Filtering happens on your computer, so the name is not sent out |
| eCourts, High Court and Supreme Court case status, High Court order PDFs, police FIR pages, Indian Kanoon | Not searched, because they need a CAPTCHA, a form or a paid account. The app opens the page; you copy the page or save the file and add it |

FIR numbers are not in the open records, so an FIR search always goes to the official pages. You confirm which match is the right person before anything is used. Records that appear to involve a child or a victim are left out, and so are orders the courts have withheld.

**Browse by state** lists criminal cases from one High Court by order date, newest first, with no name needed. It covers High Court records only, not every arrest or district court case, and a person listed may not be in custody now. "Bail cases only" appears where the court gives bail its own case type; eight courts file bail under a general criminal heading, so it cannot be picked out there. Some courts' public data stops early (Punjab and Haryana, for example); the app shows the last date. Others are mostly missing: Kerala has 108 records of any kind for 2026 against 45,796 for 2024, and Madhya Pradesh is thin from late 2026. The app compares each period with the year before and says when most cases are missing. A private person named beside the State is shown as "another", because they may be the complainant.

**Speed.** The first look at a court fetches a small copy of its public records to your user cache folder, never the order text. Later searches read that copy. It refreshes daily and stays under 1.5 GB (`SCREENER_CACHE`, `SCREENER_CACHE_MB`).

## Reading documents

Open **AI settings**, choose a provider, paste a key, choose a model and test it. OpenAI, Anthropic, Google Gemini, Mistral, Groq, DeepSeek, xAI, OpenRouter, Ollama, LM Studio and any OpenAI-compatible address are supported. The app says where a document will go before you send it. Copied eCourts pages, searching, screening and drafting need no AI.

## What it checks

| Route | Rule |
|---|---|
| Held as long as the maximum sentence | BNSS s.479(1), third proviso |
| One-third served (never convicted) or one-half served | BNSS s.479(1) |
| No charge sheet in 60 or 90 days | BNSS s.187(3), CrPC s.167(2) |
| Every charge is bailable | BNSS s.478 |
| Bail granted but still inside after 7 days | Supreme Court, SMWP (Crl.) 4/2021, 31 January 2023 |

## How it stays honest

- **AI only copies facts.** It reads the charge sheet and must quote the words each fact came from. Ordinary code checks the quote is really there and drops the fact if not. A person then confirms each date and charge.
- **Rules are plain code.** `screener/engine.py` does the legal calculation and shows each step. The draft is fixed wording, so no AI can invent a citation.
- **Missing means "not sure".** A missing, unreadable or conflicting date or charge produces a list of what is needed. A test blanks every combination of eight key fields to enforce this.
- **Records that disagree are shown side by side**, never overwritten.

## Limits a lawyer should know

- **Several charges or cases.** s.479(2) bars release where more than one offence or case is pending, and High Courts differ on how strictly. Most FIRs list several sections, so many people land in "May qualify: a point needs a lawyer".
- **Judgments were checked through published reports, not certified copies.** Read them before citing.
- **Punishment table.** BNS maximums come from the gazette's First Schedule, cross-checked against the BNS text (`tools/crosscheck_bns.py`). That check found the Schedule omits the 3-year term for first-time theft, which is corrected in `overrides.json`. IPC maximums come from an unofficial copy of the CrPC schedule. The few NDPS, Arms, POCSO, PMLA and IT Act entries were typed by hand. Any other Act needs the lawyer to enter the maximum.
- **State amendments are not covered.**
- **English only.** Hindi and other regional-language charge sheets have not been tested.
- **eCourts pages** are read by their labels. The reader was built on an invented page, so check its first real results closely.

## Privacy

Cases and API keys are stored unencrypted in `case-data/` on your computer, and git ignores that folder. Keys are never shown again or logged. The app accepts connections only from the same machine. Everything in `samples/` and `tests/` is invented. Never commit real case papers, results or screenshots; run `python tools/check_private.py` before each push.

## Before putting this on a server

The app is built for one person on one computer and has no sign-in, so **do not expose it to a network as it is**. A shared server would need:

- **Sign-in**, with a check on every request that the case belongs to the user.
- **Separate storage for each user.** Cases and AI settings now sit in one JSON file each, shared by everyone who can open the app. Use a database with a user on every row, encrypted, with backups and a deletion policy.
- **Encrypted API keys**, held per user or per organisation. A custom base URL must be limited to approved addresses, or a user could make the server call internal systems.
- **HTTPS and a production web server** in front, with request limits. The app accepts only local addresses, by design.
- **Shared search state.** Progress and stop signals live in memory, so they work with one server process only. The public record cache holds no user data and can be shared.
- **A privacy and legal review**, because it would hold many people's criminal case details in one place.

## Develop

```
pip install -r requirements-dev.txt
python -m pytest
cd ui && npm install && npm run build   # rebuilds screener/static
```

## License

The code is under the [Apache License 2.0](LICENSE). Public court data, statute text and bundled third-party libraries keep their own terms.
