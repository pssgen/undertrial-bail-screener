import { useEffect, useState } from "react"
import { Problem } from "@/components/bits"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { message, post, type Manual, type Settings } from "@/lib/api"

export type DocTarget = { source?: string; into?: string }

export function DocumentDialog({ target, onClose, manual, settings, openSettings, onDone }: {
  target: DocTarget | null; onClose: () => void; manual: Manual[]; settings: Settings; openSettings: () => void; onDone: (ids: string[]) => void
}) {
  const [source, setSource] = useState("upload")
  const [text, setText] = useState("")
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [names, setNames] = useState<string[]>([])
  useEffect(() => {
    if (target) { setSource(target.source ?? "upload"); setText(""); setFile(null); setError(""); setNames([]) }
  }, [target])
  const how = manual.find((m) => m.id === source)

  async function send(pick = "") {
    setBusy(true); setError("")
    const q = new URLSearchParams({ source, name: file ? file.name.replace(/^.*(?=\.)/, "document") : "pasted.txt", pick, into: target?.into ?? "" })
    try {
      const r = await post<{ ids?: string[]; choose?: string[] }>("/api/document?" + q, file ?? new Blob([text]))
      if (r.choose) setNames(r.choose)
      else onDone(r.ids!)
    } catch (e) { setError(message(e)) }
    setBusy(false)
  }
  return (
    <Dialog open={!!target} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-lg">
        {names.length ? (
          <>
            <DialogHeader>
              <DialogTitle>Who are you screening?</DialogTitle>
              <DialogDescription>This case lists several accused people.</DialogDescription>
            </DialogHeader>
            <div className="flex flex-col gap-2">{names.map((n) => <Button key={n} variant="outline" className="h-auto justify-start py-2 text-left whitespace-normal" disabled={busy} onClick={() => send(n)}>{n}</Button>)}</div>
            {error && <Problem>{error}</Problem>}
          </>
        ) : (
          <>
            <DialogHeader>
              <DialogTitle>Add a document</DialogTitle>
              <DialogDescription>A charge sheet, FIR, court order, custody certificate or copied eCourts page.</DialogDescription>
            </DialogHeader>
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="src">Where is it from?</FieldLabel>
                <NativeSelect id="src" className="w-full" value={source} onChange={(e) => setSource(e.target.value)}>
                  <NativeSelectOption value="upload">A paper or file I hold</NativeSelectOption>
                  {manual.map((m) => <NativeSelectOption key={m.id} value={m.id}>{m.label}</NativeSelectOption>)}
                </NativeSelect>
                {how && <FieldDescription>{how.how}</FieldDescription>}
              </Field>
              <Field>
                <FieldLabel htmlFor="file">File</FieldLabel>
                <Input id="file" type="file" accept=".pdf,.txt,.html,.htm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              </Field>
              {!file && (
                <Field>
                  <FieldLabel htmlFor="text">Or paste the page</FieldLabel>
                  <Textarea id="text" className="max-h-40 min-h-24" value={text} onChange={(e) => setText(e.target.value)} />
                </Field>
              )}
              <p className="text-sm text-muted-foreground">
                eCourts case pages are read without AI.{" "}
                {settings.ready ? <>{settings.destination} <Button variant="link" size="sm" className="h-auto p-0" onClick={openSettings}>Change</Button></>
                  : <>Other documents need an AI provider. <Button variant="link" size="sm" className="h-auto p-0" onClick={openSettings}>Choose one</Button></>}
              </p>
              {error && <Problem>{error}</Problem>}
            </FieldGroup>
            <DialogFooter>
              {busy && <span className="mr-auto self-center text-sm text-muted-foreground" role="status">Reading. Local models can take minutes.</span>}
              <Button disabled={busy || (!file && !text.trim())} onClick={() => send()}>{busy && <Spinner />}Read document</Button>
            </DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
