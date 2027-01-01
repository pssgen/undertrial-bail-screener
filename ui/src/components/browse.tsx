import { useEffect, useRef, useState } from "react"
import { ChevronLeft, ChevronRight, ListFilter } from "lucide-react"
import { Link, Problem } from "@/components/bits"
import { ConfirmBar, RecordItem } from "@/components/records"
import { Busy } from "@/components/search"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { ItemGroup } from "@/components/ui/item"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Spinner } from "@/components/ui/spinner"
import { day, message, post, type CourtRecord, type Listed, type Place } from "@/lib/api"

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
const before = (s: string, days: number) => { const d = new Date(s + "T00:00"); d.setDate(d.getDate() - days); return iso(d) }
type Ask = { state: string; from: string; to: string; bail: boolean; page: number }

export function Browse({ places, onActive, onScreened }: { places: Place[]; onActive: (a: boolean) => void; onScreened: (id: string) => void }) {
  const today = iso(new Date())
  const [state, setState] = useState("")
  const [from, setFrom] = useState(before(today, 30))
  const [to, setTo] = useState(today)
  const [bail, setBail] = useState(false)
  const [shown, setShown] = useState<Ask | null>(null)
  const [list, setList] = useState<Listed | null>(null)
  const [error, setError] = useState("")
  const [job, setJob] = useState("")
  const [picked, setPicked] = useState<CourtRecord[]>([])
  const running = useRef("")
  const top = useRef<HTMLDivElement>(null)
  const stop = (j: string) => { if (j) post("/api/search/cancel", { job: j }).catch(() => {}) }
  useEffect(() => () => stop(running.current), [])
  const place = places.find((p) => p.name === state)

  async function load(ask: Ask) {
    stop(running.current)
    const j = crypto.randomUUID()
    running.current = j; setJob(j); setShown(ask); setError(""); setPicked([]); setList(null); onActive(true)
    try {
      const r = await post<Listed>("/api/browse", { ...ask, job: j })
      if (running.current === j) setList(r)
    } catch (e) { if (running.current === j) setError(message(e)) }
    if (running.current === j) { running.current = ""; setJob("") }
  }
  const turn = (page: number) => { load({ ...shown!, page }); top.current?.scrollIntoView() }
  return (
    <div className="flex flex-col gap-6">
      <form className="grid grid-cols-2 items-end gap-3 sm:grid-cols-[1fr_9.5rem_9.5rem_auto]" onSubmit={(e) => { e.preventDefault(); if (state) load({ state, from, to, bail: bail && !!place?.bail, page: 1 }) }}>
        <Field className="col-span-2 sm:col-span-1">
          <FieldLabel htmlFor="state">State or union territory</FieldLabel>
          <NativeSelect id="state" className="w-full" value={state} onChange={(e) => setState(e.target.value)}>
            <NativeSelectOption value="">Choose a state</NativeSelectOption>
            {places.map((p) => <NativeSelectOption key={p.name} value={p.name}>{p.name}</NativeSelectOption>)}
          </NativeSelect>
        </Field>
        <Field><FieldLabel htmlFor="from">Order date from</FieldLabel><Input id="from" type="date" required max={to} value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Field><FieldLabel htmlFor="to">to</FieldLabel><Input id="to" type="date" required min={from} max={today} value={to} onChange={(e) => setTo(e.target.value)} /></Field>
        <Button type="submit" className="col-span-2 sm:col-span-1" disabled={!state || !!job}>{job ? <Spinner /> : <ListFilter />}Show cases</Button>
        <div className="col-span-2 flex flex-col gap-1 text-sm text-muted-foreground sm:col-span-4">
          {place && (place.bail
            ? <label className="flex items-center gap-2 text-foreground"><Checkbox checked={bail} onCheckedChange={(c) => setBail(c === true)} />Bail cases only</label>
            : <p>{place.court} files bail under a general criminal heading, so bail cases cannot be picked out.</p>)}
          {place?.note && <p>{place.note}</p>}
          <p>High Court records only. They do not include every arrest or district court case, and a person listed may not be in custody now.</p>
        </div>
      </form>

      {shown && (
        <section ref={top} className="flex scroll-mt-4 flex-col gap-3" aria-busy={!!job}>
          <div role="status">
            <h2 className="text-lg font-semibold">{list ? (list.total ? `${list.total.toLocaleString("en-IN")} ${list.total === 1 ? "case" : "cases"}` : "No cases found") : shown.state}</h2>
            <p className="text-sm text-muted-foreground">{list ? `${list.searched}. Newest order first.` : job ? "Reading this High Court's records. Usually a few seconds." : ""}</p>
          </div>
          {job && <Busy job={job} all={false} onStop={() => stop(job)} />}
          {error && <><Problem>{error}</Problem><Button className="self-start" variant="outline" size="sm" onClick={() => load(shown)}>Try again</Button></>}
          {list && !list.usual && list.newest && list.newest < before(shown.to, 7) && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span>The public records for this court stop at {day(list.newest)}.</span>
              {!list.total && <Button size="sm" variant="outline" onClick={() => { const f = before(list.newest, 30); setFrom(f); setTo(list.newest); load({ ...shown, from: f, to: list.newest, page: 1 }) }}>Show the 30 days before that</Button>}
            </div>
          )}
          {list && list.usual > 0 ? (
            <Alert>
              <AlertTitle>Most cases are missing from the public data</AlertTitle>
              <AlertDescription>
                It has {list.found.toLocaleString("en-IN")} {list.found === 1 ? "record" : "records"} of any kind from {list.court} for these dates. Going by the year before, about {list.usual.toLocaleString("en-IN")} would be usual.{" "}
                <Link href="https://hcservices.ecourts.gov.in/">Look on the court's official page</Link>
              </AlertDescription>
            </Alert>
          ) : list && !list.total && <p className="text-sm">{list.found ? `The public data has ${list.found.toLocaleString("en-IN")} ${list.found === 1 ? "record" : "records"} from this court for these dates, and none is a ${shown.bail ? "bail" : "criminal"} case.` : "The public data has no records from this court for these dates."}</p>}
          {list && list.results.length > 0 && <ItemGroup className="gap-2">{list.results.map((r) => (
            <RecordItem key={r.id} r={r} on={picked.some((x) => x.id === r.id)} onToggle={(on) => setPicked(on ? [...picked, r] : picked.filter((x) => x.id !== r.id))} />
          ))}</ItemGroup>}
          <ConfirmBar picked={picked} onScreened={onScreened} />
          {list && list.pages > 1 && (
            <nav className="flex items-center justify-between gap-2" aria-label="Pages">
              <Button variant="outline" size="sm" disabled={list.page <= 1} onClick={() => turn(list.page - 1)}><ChevronLeft />Newer</Button>
              <span className="text-sm text-muted-foreground">Page {list.page} of {list.pages}</span>
              <Button variant="outline" size="sm" disabled={list.page >= list.pages} onClick={() => turn(list.page + 1)}>Older<ChevronRight /></Button>
            </nav>
          )}
          {list && list.hidden > 0 && <p className="text-sm text-muted-foreground">{list.hidden} that may involve a child or identify a victim were left out.</p>}
        </section>
      )}
    </div>
  )
}
