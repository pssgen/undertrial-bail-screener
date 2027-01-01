# Undertrial bail screener

Finds people in Indian jails who are awaiting trial and may already qualify for release, shows the working, and drafts the application for a lawyer.

> **Unfinished. Do not use it on real cases yet.** No lawyer has reviewed the rules, and it has only been tried on made-up cases.

India held 371,440 undertrial prisoners at the end of 2024. That year jails identified 968 as eligible under the law that frees long-held undertrials, and superintendents moved 467 applications ([Prison Statistics India 2024, Table 7.4](https://www.ncrb.mha.gov.in/uploads/files/PSI-2024ason26022026.pdf)).

**This is a screening aid, not legal advice.** It never says a person is ineligible. A lawyer checks every flag, and the court decides.

## Run it

Needs Python 3.10 or later.

```
pip install -r requirements.txt
python -m screener
```

Your browser opens the app. Choose **Add register** and pick `samples/register.csv` (made up) to see every kind of result. To screen a register without the app:

```
python -m screener samples/register.csv --as-of 01/01/2027 > worklist.csv
```

To read charge sheets, pick one:

- **On this computer:** install [Ollama](https://ollama.com), then `ollama pull qwen2.5-coder:7b`. Nothing leaves the machine. Text only and slow: about 5 minutes for the one-page sample on a laptop. In testing it copied the FIR's sections instead of the final charge; the app warned about the mismatch, but you must check. Set `OLLAMA_MODEL` to use another model.
- **Claude** (`claude-opus-5-6`): reads scans too. This path has been tested against a simulated reply only, not the live service. `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`. The whole document goes to Anthropic, which needs 30-day retention for this model; if it declines a request, another Claude model may answer.

Screening and drafting need no AI.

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
- It has been tested only on made-up cases, never on real ones.

## Privacy

Cases are stored unencrypted in `case-data/` on your computer, and git ignores that folder. The app accepts connections only from the same machine. Never put real case files in this repository. All names in `samples/` and `tests/` are invented.

## Develop

```
pip install -r requirements-dev.txt
python -m pytest
```
