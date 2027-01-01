import { useState } from "react"
import { SearchIcon, X } from "lucide-react"
import { Link, Problem } from "@/components/bits"
import { Button, buttonVariants } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Item, ItemActions, ItemContent, ItemDescription, ItemGroup, ItemTitle } from "@/components/ui/item"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { day, message, post, type CourtRecord, type Found, type Sources } from "@/lib/api"

const BY = { name: "Name", fir: "FIR number", case: "Case number", cnr: "CNR" }
const HINT = { name: "Full name of the arrested person", fir: "412/2025", case: "4657/2024", cnr: "16 letters and digits" }
type By = keyof typeof BY
type State = { busy: boolean; error?: string; found?: Found }
const SOURCE = { hc: "High Court records", sc: "Supreme Court records" }
type Src = keyof typeof SOURCE

export function Search({ sources, into, onActive, onScreened, onDocument }: {
  sources: Sources; into?: { id: string; name: string }; onActive?: (a: boolean) => void; onScreened: (id: string) => void; onDocument: (source: string) => void
}) {
  const [by, setBy] = useState<By>("name")
  const [q, setQ] = useState(into?.name ?? "")
  const [court, setCourt] = useState("")
  const [years, setYears] = useState("3")
  const [done, setDone] = useState<{ by: By; q: string } | null>(null)
  const [state, setState] = useState<Partial<Record<Src, State>>>({})
  const [picked, setPicked] = useState<CourtRecord[]>([])
  const [name, setName] = useState("")
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")

  async function one(source: Src, b: By, text: string) {
    setState((s) => ({ ...s, [source]: { busy: true } }))
    try {
      const found = await post<Found>("/api/search", { source, by: b, q: text, court, years: +years })
      setState((s) => ({ ...s, [source]: { busy: false, found } }))
    } catch (e) { setState((s) => ({ ...s, [source]: { busy: false, error: message(e) } })) }
  }
  function go(e: React.FormEvent) {
    e.preventDefault()
    if (!q.trim()) return
    setDone({ by, q }); setPicked([]); setError(""); setState({}); setName(into?.name ?? (by === "name" ? q.trim() : "")); onActive?.(true)
    if (by !== "fir") (["hc", "sc"] as Src[]).forEach((s) => one(s, by, q))
  }
  function clear() { setDone(null); setState({}); setPicked([]); setQ(""); onActive?.(false) }
  function toggle(r: CourtRecord, on: boolean) {
    const next = on ? [...picked, r] : picked.filter((x) => x.id !== r.id)
    setPicked(next)
    if (!into && done?.by !== "name") setName(next[0]?.first_party ?? "")
  }
  async function screen() {
    setSaving(true); setError("")
    try { onScreened((await post<{ ids: string[] }>("/api/records", { name, results: picked, into: into?.id })).ids[0]) } catch (e) { setError(message(e)) }
    setSaving(false)
  }
  const busy = Object.values(state).some((s) => s?.busy)
  return (
    <div className="flex flex-col gap-6">
      <form onSubmit={go} className="grid gap-3 sm:grid-cols-[9.5rem_1fr_auto]" role="search">
        <NativeSelect aria-label="Search by" className="w-full" value={by} onChange={(e) => setBy(e.target.value as By)}>
          {Object.entries(BY).map(([k, v]) => <NativeSelectOption key={k} value={k}>{v}</NativeSelectOption>)}
        </NativeSelect>
        <Input aria-label={BY[by]} value={q} placeholder={HINT[by]} autoComplete="off" onChange={(e) => setQ(e.target.value)} />
        <Button type="submit" disabled={busy || !q.trim()}>{busy ? <Spinner /> : <SearchIcon />}Search</Button>
        {by !== "fir" && (
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground sm:col-span-3">
            <NativeSelect size="sm" aria-label="High Court" value={court} onChange={(e) => setCourt(e.target.value)}>
              <NativeSelectOption value="">All High Courts (slower)</NativeSelectOption>
              {Object.entries(sources.courts).map(([k, v]) => <NativeSelectOption key={k} value={k}>{v} High Court</NativeSelectOption>)}
            </NativeSelect>
            {by === "name" && (
              <NativeSelect size="sm" aria-label="Years to search" value={years} onChange={(e) => setYears(e.target.value)}>
                {[1, 3, 5, 10].map((y) => <NativeSelectOption key={y} value={String(y)}>{y === 1 ? "This year" : `Last ${y} years`}</NativeSelectOption>)}
              </NativeSelect>
            )}
          </div>
        )}
      </form>

      {done && (
        <div className="flex flex-col gap-8">
          <div className="flex items-center justify-between gap-2">
            <h2 className="min-w-0 truncate text-lg font-semibold">Results for “{done.q}”</h2>
            <Button variant="ghost" size="sm" onClick={clear}><X />Clear</Button>
          </div>
          {(Object.keys(SOURCE) as Src[]).map((s) => {
            const st = state[s]
            if (!st) return null
            const f = st.found
            return (
              <section key={s} className="flex flex-col gap-3" aria-busy={st.busy}>
                <div>
                  <h3 className="font-medium">{SOURCE[s]}</h3>
                  <p className="text-sm text-muted-foreground" role="status">
                    {st.busy ? (court || s === "sc" ? "Searching. Usually under half a minute." : "Searching every High Court. This can take a few minutes.") : f ? `Searched ${f.searched}.` : "Not searched."}
                  </p>
                </div>
                {st.busy && [0, 1].map((i) => <Skeleton key={i} className="h-20 w-full rounded-lg" />)}
                {st.error && <><Problem>{st.error}</Problem><Button className="self-start" variant="outline" size="sm" onClick={() => one(s, done.by, done.q)}>Try again</Button></>}
                {f && !f.results.length && <p className="text-sm">No matching {s === "hc" ? "criminal case" : "judgment"} found here. Many cases never reach this court, so check the official pages below.</p>}
                {f && f.results.length > 0 && (
                  <ItemGroup className="gap-2">
                    {f.results.map((r) => {
                      const on = picked.some((x) => x.id === r.id)
                      return (
                        <Item key={r.id} variant="outline" className={on ? "border-primary" : ""} render={<label />}>
                          <Checkbox className="self-start mt-0.5" checked={on} onCheckedChange={(c) => toggle(r, c === true)} aria-label={`This is the right case: ${r.title}`} />
                          <ItemContent className="min-w-0">
                            <ItemTitle className="w-auto break-words">{r.second_party ? `${r.first_party} v. ${r.second_party}` : r.title}</ItemTitle>
                            <ItemDescription className="line-clamp-none">
                              {[r.court, r.case_number, r.registered && `filed ${day(r.registered)}`, r.latest && `latest order ${day(r.latest)}`, r.outcome].filter(Boolean).join(" · ")}
                              {r.cnr && <span className="block break-all">CNR {r.cnr}</span>}
                            </ItemDescription>
                            <span className="text-sm text-muted-foreground"><Link href={r.url}>Official source</Link> · <Link href={r.dataset_url}>Open dataset</Link> · seen {day(r.retrieved)}</span>
                          </ItemContent>
                        </Item>
                      )
                    })}
                  </ItemGroup>
                )}
                {f && (f.more > 0 || f.capped || f.left_out.not_criminal > 0 || f.left_out.protected > 0) && (
                  <p className="text-sm text-muted-foreground">
                    {[f.capped ? "There are too many matches to show. Choose one court or add more of the name." : f.more > 0 && `${f.more} more matches. Add more of the name to narrow it.`,
                      f.left_out.not_criminal > 0 && `${f.left_out.not_criminal} that do not look criminal were left out.`,
                      f.left_out.protected > 0 && `${f.left_out.protected} that may involve a child or victim were left out.`].filter(Boolean).join(" ")}
                  </p>
                )}
              </section>
            )
          })}

          {picked.length > 0 && (
            <div className="sticky bottom-4 z-10 flex flex-col gap-3 rounded-lg border bg-card p-4 shadow-lg">
              <p className="text-sm">Names repeat. Check the court, dates and case before you go on.</p>
              <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                {!into && <Field className="flex-1"><FieldLabel htmlFor="who">Name of the accused</FieldLabel><Input id="who" value={name} onChange={(e) => setName(e.target.value)} /></Field>}
                <Button disabled={saving || !name.trim()} onClick={screen}>{saving && <Spinner />}{into ? "Add" : "This is the right person"} ({picked.length} {picked.length === 1 ? "record" : "records"})</Button>
              </div>
              {error && <Problem>{error}</Problem>}
            </div>
          )}

          <section className="flex flex-col gap-3">
            <div>
              <h3 className="font-medium">Not searched: open these yourself</h3>
              <p className="text-sm text-muted-foreground">{done.by === "fir" ? "FIR numbers are not in the open court records. " : ""}These official and published sources cannot be searched from here. Open one, then bring back what you find.</p>
            </div>
            <ItemGroup className="gap-2">
              {sources.manual.filter((m) => m.by.includes(done.by)).map((m) => (
                <Item key={m.id} variant="outline">
                  <ItemContent className="min-w-0 basis-60"><ItemTitle>{m.label}</ItemTitle><ItemDescription className="line-clamp-none">{m.why}. {m.how}</ItemDescription></ItemContent>
                  <ItemActions>
                    <a className={buttonVariants({ variant: "outline", size: "sm" })} href={m.url} target="_blank" rel="noreferrer">Open</a>
                    <Button variant="secondary" size="sm" onClick={() => onDocument(m.id)}>Add result</Button>
                  </ItemActions>
                </Item>
              ))}
            </ItemGroup>
          </section>
        </div>
      )}
    </div>
  )
}
