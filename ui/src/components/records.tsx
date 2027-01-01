import { useEffect, useState } from "react"
import { Link, Problem } from "@/components/bits"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Field, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Item, ItemContent, ItemDescription, ItemTitle } from "@/components/ui/item"
import { Spinner } from "@/components/ui/spinner"
import { day, message, post, type CourtRecord } from "@/lib/api"

export function RecordItem({ r, on, onToggle }: { r: CourtRecord; on: boolean; onToggle: (on: boolean) => void }) {
  return (
    <Item variant="outline" className={on ? "border-primary" : ""} render={<label />}>
      <Checkbox className="mt-0.5 self-start" checked={on} onCheckedChange={(c) => onToggle(c === true)} aria-label={`This is the right case: ${r.title}`} />
      <ItemContent className="min-w-0">
        <ItemTitle className="w-auto break-words">{r.second_party ? `${r.first_party} v. ${r.second_party}` : r.title}</ItemTitle>
        <ItemDescription className="line-clamp-none">
          {[r.court, r.case_number, r.latest && `latest order ${day(r.latest)}`, r.registered && `registered ${day(r.registered)}`, r.outcome].filter(Boolean).join(" · ")}
          {r.cnr && <span className="block break-all">CNR {r.cnr}</span>}
        </ItemDescription>
        <span className="text-sm text-muted-foreground"><Link href={r.url}>Official source</Link> · <Link href={r.dataset_url}>Open dataset</Link> · seen {day(r.retrieved)}</span>
      </ItemContent>
    </Item>
  )
}

export function ConfirmBar({ picked, startName, into, onScreened }: { picked: CourtRecord[]; startName?: string; into?: { id: string; name: string }; onScreened: (id: string) => void }) {
  const suggested = into?.name ?? startName ?? picked[0]?.accused ?? ""
  const [name, setName] = useState(suggested)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  useEffect(() => { setName(suggested); setError("") }, [suggested])
  if (!picked.length) return null
  async function screen() {
    setSaving(true); setError("")
    try { onScreened((await post<{ ids: string[] }>("/api/records", { name, results: picked, into: into?.id })).ids[0]) } catch (e) { setError(message(e)) }
    setSaving(false)
  }
  return (
    <div className="sticky bottom-4 z-10 flex flex-col gap-3 rounded-lg border bg-card p-4 shadow-lg">
      <p className="text-sm">Names repeat. Check the court, dates and case before you go on.</p>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        {!into && <Field className="flex-1"><FieldLabel htmlFor="who">Name of the accused</FieldLabel><Input id="who" value={name} onChange={(e) => setName(e.target.value)} /></Field>}
        <Button disabled={saving || !name.trim()} onClick={screen}>{saving && <Spinner />}{into ? "Add" : "This is the right person"} ({picked.length} {picked.length === 1 ? "record" : "records"})</Button>
      </div>
      {error && <Problem>{error}</Problem>}
    </div>
  )
}
