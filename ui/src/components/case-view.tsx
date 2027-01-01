import { useState } from "react"
import { ArrowLeft, ChevronDown, Download, FilePlus, MoreHorizontal, Pencil, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { FactInput, Link, Problem, StatusBadge } from "@/components/bits"
import { Search } from "@/components/search"
import { Button, buttonVariants } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Field, FieldLabel } from "@/components/ui/field"
import { Spinner } from "@/components/ui/spinner"
import { CAN_DRAFT, day, LABELS, message, post, YES_NO, type Finding, type Row, type Sources } from "@/lib/api"

const DECIDES = ["sections", "arrest_date", "remand_date", "out_of_custody", "chargesheet_filed", "chargesheet_date", "prior_conviction", "other_cases", "accused_delay_days", "bail_granted_date", "lawyer_max"]
const ASK = ["name", "sections", "arrest_date", "remand_date", "chargesheet_filed", "chargesheet_date", "prior_conviction", "other_cases"]

function Bullets({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <div className="flex flex-col gap-1.5">
      <h3 className="text-sm font-medium">{title}</h3>
      <ul className="flex list-disc flex-col gap-1 pl-5 text-sm text-muted-foreground">{items.map((i) => <li key={i} className="break-words">{i}</li>)}</ul>
    </div>
  )
}

function FindingCard({ f, label, id, asOf }: { f: Finding; label: string; id: string; asOf: string }) {
  return (
    <Card>
      <CardHeader>
        <div><StatusBadge status={f.status} label={label} /></div>
        <CardTitle className="text-lg">{f.title}</CardTitle>
        <CardDescription>{f.rule}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <Bullets title="Needed to be sure" items={f.needs} />
        <Bullets title="Dates and calculation" items={f.steps} />
        <Bullets title="For the lawyer to decide" items={f.points} />
      </CardContent>
      {CAN_DRAFT.includes(f.status) && (
        <CardFooter className="flex-wrap gap-3">
          <a className={buttonVariants()} href={`/api/cases/${id}/draft?route=${f.route}&as_of=${asOf}`}><Download />Draft application</a>
          <span className="text-sm text-muted-foreground">Word file for a lawyer to check and sign.</span>
        </CardFooter>
      )}
    </Card>
  )
}

export function CaseView({ row, fields, statuses, asOf, sources, onBack, onChanged, onDocument }: {
  row: Row; fields: string[]; statuses: Record<string, string>; asOf: string; sources: Sources
  onBack: () => void; onChanged: () => Promise<unknown>; onDocument: (source?: string) => void
}) {
  const c = row.case
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [editing, setEditing] = useState("")
  const [value, setValue] = useState("")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [removing, setRemoving] = useState(false)
  const [first, ...rest] = row.result.findings
  const filled = fields.filter((f) => c[f] || c.conflicts?.[f] || c.evidence?.[f]?.problem)
  const filedNo = /^n/i.test(draft.chargesheet_filed ?? c.chargesheet_filed ?? "")
  const ask = ASK.filter((f) => !c[f] && !(f === "chargesheet_date" && filedNo))
  const unknownMax = row.result.findings.some((f) => f.needs.some((n) => n.includes("offence table")))
  if (unknownMax && !c.lawyer_max) ask.push("lawyer_max")
  const extra = fields.filter((f) => !filled.includes(f) && !ask.includes(f))
  const unconfirmed = (c.unconfirmed ?? []).filter((f) => !c.conflicts?.[f])

  async function save(ch: Record<string, string>) {
    if (!Object.keys(ch).length) return
    setBusy(true); setError("")
    try { await post(`/api/cases/${c.id}`, ch); await onChanged(); setDraft({}); setEditing("") } catch (e) { setError(message(e)) }
    setBusy(false)
  }
  // facts that decide the result, or need attention, stay in view; the rest fold away
  const needsLook = (f: string) => !!c.conflicts?.[f] || unconfirmed.includes(f) || !!c.evidence?.[f]?.problem
  const used = filled.filter((f) => DECIDES.includes(f) || needsLook(f))
  const other = filled.filter((f) => !used.includes(f))
  // the commonest source is named once at the top; a row shows its own only when it differs
  const src = (f: string) => { const e = c.evidence?.[f]; return e?.source ? JSON.stringify([e.source, e.url ?? "", e.date ?? ""]) : c.source === "register" ? JSON.stringify(["Imported jail register", "", ""]) : "" }
  const tally = filled.map(src).filter(Boolean)
  const main = tally.sort((x, y) => tally.filter((t) => t === y).length - tally.filter((t) => t === x).length)[0] ?? ""
  const source = (s: string) => { const [label, url, date] = JSON.parse(s); return <><Link href={url}>{label}</Link>{date && `, ${day(date)}`}</> }
  const plain = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "")
  const factRow = (f: string) => {
    const ev = c.evidence?.[f], cf = c.conflicts?.[f], v = YES_NO.includes(f) ? { yes: "Yes", no: "No" }[c[f]?.toLowerCase()] ?? c[f] : c[f]
    const quote = ev?.quote && !plain(ev.quote).endsWith(plain(c[f] ?? "")) || ev?.problem ? ev?.quote : ""
    return (
      <div key={f} className="grid grid-cols-[1fr_auto] items-start gap-x-3 gap-y-0.5 border-b py-2 text-sm last:border-b-0 sm:grid-cols-[11rem_1fr_auto]">
        <div className="text-muted-foreground max-sm:col-span-2 sm:py-1">{LABELS[f]}</div>
        <div className="min-w-0 sm:py-1">
          {editing === f ? (
            <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); save({ [f]: value }) }}>
              <div className="min-w-40 flex-1"><FactInput id={"e-" + f} field={f} value={value} onChange={setValue} /></div>
              <Button type="submit" disabled={busy}>Save</Button>
              <Button type="button" variant="ghost" onClick={() => setEditing("")}>Cancel</Button>
            </form>
          ) : <div className="font-medium break-words">{v || "Not known"}</div>}
          {cf && (
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <span>The records disagree. Use:</span>
              {cf.map((x) => <Button key={x} size="sm" variant="outline" disabled={busy} onClick={() => save({ [f]: x })}>{x}</Button>)}
            </div>
          )}
          {quote && <div className="break-words text-muted-foreground">“{quote}”{ev?.page ? `, page ${ev.page}` : ""}</div>}
          {ev?.problem && <div>{ev.rejected ? `Read as “${ev.rejected}” but not used: ` : "Check: "}{ev.problem}.</div>}
          {src(f) && src(f) !== main && <div className="text-muted-foreground">{source(src(f))}</div>}
        </div>
        {editing !== f && (
          <div className="flex items-center gap-1">
            {unconfirmed.includes(f) && <Button size="sm" variant="secondary" disabled={busy} onClick={() => save({ [f]: c[f] })}>Confirm</Button>}
            <Button size="icon-sm" variant="ghost" aria-label={`Edit ${LABELS[f]}`} onClick={() => { setEditing(f); setValue(c[f] ?? "") }}><Pencil /></Button>
          </div>
        )}
      </div>
    )
  }
  const form = (list: string[]) => (
    <form onSubmit={(e) => { e.preventDefault(); save(Object.fromEntries(Object.entries(draft).filter(([, v]) => v))) }} className="flex flex-col gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        {list.map((f) => <Field key={f}><FieldLabel htmlFor={"f-" + f}>{LABELS[f]}</FieldLabel><FactInput id={"f-" + f} field={f} value={draft[f] ?? ""} onChange={(v) => setDraft({ ...draft, [f]: v })} /></Field>)}
      </div>
      <Button type="submit" className="self-start" disabled={busy || !Object.values(draft).some(Boolean)}>{busy && <Spinner />}Save and check again</Button>
    </form>
  )
  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start gap-2">
        <Button variant="ghost" size="icon" aria-label="Back to cases" onClick={onBack}><ArrowLeft /></Button>
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-semibold tracking-tight break-words">{c.name || "Name missing"}</h1>
          <p className="text-sm text-muted-foreground">{[c.prison, c.fir_number && `FIR ${c.fir_number}`, c.police_station && `PS ${c.police_station}`, row.result.days_in_custody != null && `${row.result.days_in_custody} days in custody`].filter(Boolean).join(" · ") || "Add the charges and custody dates to get a result."}</p>
        </div>
        <Button variant="outline" onClick={() => onDocument()}><FilePlus /><span className="max-sm:sr-only">Add document</span></Button>
        <DropdownMenu>
          <DropdownMenuTrigger render={<Button variant="ghost" size="icon" aria-label="More actions" />}><MoreHorizontal /></DropdownMenuTrigger>
          <DropdownMenuContent align="end"><DropdownMenuItem variant="destructive" onClick={() => setRemoving(true)}><Trash2 />Delete case</DropdownMenuItem></DropdownMenuContent>
        </DropdownMenu>
      </div>
      {error && <Problem>{error}</Problem>}

      <FindingCard f={first} label={statuses[first.status]} id={c.id} asOf={asOf} />

      {ask.length > 0 && (
        <Card>
          <CardHeader><CardTitle>Add what is missing</CardTitle><CardDescription>Leave anything you do not know. The custody warrant shows the arrest and remand dates.</CardDescription></CardHeader>
          <CardContent>{form(ask)}</CardContent>
        </Card>
      )}

      {rest.length > 0 && (
        <Collapsible>
          <CollapsibleTrigger render={<Button variant="ghost" className="-ml-2" />}><ChevronDown />Other rules checked ({rest.length})</CollapsibleTrigger>
          <CollapsibleContent className="flex flex-col gap-4 pt-3">{rest.map((f) => <FindingCard key={f.route} f={f} label={statuses[f.status]} id={c.id} asOf={asOf} />)}</CollapsibleContent>
        </Collapsible>
      )}

      {!!c.reader_notes?.length && <Card><CardHeader><CardTitle>Check these</CardTitle></CardHeader><CardContent><ul className="flex list-disc flex-col gap-1 pl-5 text-sm">{c.reader_notes.map((n) => <li key={n}>{n}</li>)}</ul></CardContent></Card>}

      <Card>
        <CardHeader>
          <CardTitle>Facts and sources</CardTitle>
          <CardDescription>
            {main && <>{tally.every((t) => t === main) ? "All from " : "From "}{source(main)}{tally.every((t) => t === main) ? "." : ", unless noted."} </>}
            {unconfirmed.length > 0 && "Compare each marked fact with its source, then confirm it."}
          </CardDescription>
          {unconfirmed.length > 1 && <CardAction><Button size="sm" variant="outline" disabled={busy} onClick={() => save(Object.fromEntries(unconfirmed.map((f) => [f, c[f]])))}>I checked all {unconfirmed.length}</Button></CardAction>}
        </CardHeader>
        <CardContent className="flex flex-col">
          {used.map(factRow)}
          {other.length > 0 && (
            <Collapsible className="pt-2">
              <CollapsibleTrigger render={<Button variant="ghost" size="sm" className="-ml-2" />}><ChevronDown />Other details ({other.length})</CollapsibleTrigger>
              <CollapsibleContent>{other.map(factRow)}</CollapsibleContent>
            </Collapsible>
          )}
          {!filled.length && <p className="text-sm text-muted-foreground">Nothing recorded yet.</p>}
          {extra.length > 0 && (
            <Collapsible className="pt-2">
              <CollapsibleTrigger render={<Button variant="ghost" size="sm" className="-ml-2" />}><ChevronDown />Add other facts</CollapsibleTrigger>
              <CollapsibleContent className="pt-3">{form(extra)}</CollapsibleContent>
            </Collapsible>
          )}
        </CardContent>
      </Card>

      {!!c.records?.length && (
        <Card>
          <CardHeader><CardTitle>Court records</CardTitle></CardHeader>
          <CardContent className="flex flex-col gap-4">
            {c.records.map((r) => (
              <div key={r.cnr || r.title} className="text-sm">
                <div className="font-medium break-words">{r.title}</div>
                <div className="text-muted-foreground">{[r.court, r.registered && `filed ${day(r.registered)}`, r.next_hearing && `next hearing ${day(r.next_hearing)}`, r.outcome].filter(Boolean).join(" · ")}</div>
                {r.cnr && <div className="break-all text-muted-foreground">CNR {r.cnr}</div>}
                {r.orders.slice(0, 5).map((o) => <div key={o.date + o.judge} className="text-muted-foreground">{["Order " + (day(o.date) || "undated"), o.judge, o.outcome].filter(Boolean).join(" · ")}</div>)}
                <div className="text-muted-foreground"><Link href={r.url}>Official source</Link>{r.dataset_url && <> · <Link href={r.dataset_url}>Open dataset</Link></>} · seen {day(r.retrieved)}</div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
      <Collapsible>
        <CollapsibleTrigger render={<Button variant="ghost" className="-ml-2" />}><ChevronDown />Search court records for this person</CollapsibleTrigger>
        <CollapsibleContent className="pt-3"><Search sources={sources} into={{ id: c.id, name: c.name }} onScreened={async () => { await onChanged(); toast("Records added") }} onDocument={onDocument} /></CollapsibleContent>
      </Collapsible>

      <Dialog open={removing} onOpenChange={setRemoving}>
        <DialogContent>
          <DialogHeader><DialogTitle>Delete this case?</DialogTitle><DialogDescription>It is removed from this computer and cannot be brought back.</DialogDescription></DialogHeader>
          <DialogFooter><Button variant="outline" onClick={() => setRemoving(false)}>Keep it</Button>
            <Button variant="destructive" onClick={async () => { try { await post(`/api/cases/${c.id}/delete`, {}); toast("Case deleted"); onBack() } catch (e) { setError(message(e)); setRemoving(false) } }}>Delete case</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
