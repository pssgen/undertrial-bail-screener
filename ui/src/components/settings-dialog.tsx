import { useEffect, useState } from "react"
import { toast } from "sonner"
import { Problem } from "@/components/bits"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Spinner } from "@/components/ui/spinner"
import { message, post, type Settings } from "@/lib/api"

export function SettingsDialog({ open, onOpenChange, settings, onSaved }: { open: boolean; onOpenChange: (o: boolean) => void; settings: Settings; onSaved: (s: Settings) => void }) {
  const [provider, setProvider] = useState("")
  const [url, setUrl] = useState("")
  const [key, setKey] = useState("")
  const [model, setModel] = useState("")
  const [models, setModels] = useState<string[]>([])
  const [busy, setBusy] = useState("")
  const [error, setError] = useState("")
  const [ok, setOk] = useState("")
  useEffect(() => {
    if (!open) return
    setProvider(settings.provider); setUrl(settings.base_url); setModel(settings.model); setKey(""); setModels([]); setError(""); setOk("")
  }, [open, settings])

  const p = settings.providers.find((x) => x.id === provider)
  const saved = settings.has_key && provider === settings.provider && (!p?.custom_url || url === settings.base_url)
  const change = { provider, base_url: p?.custom_url ? url : "", model, key }
  const act = (name: string, fn: () => Promise<void>) => async () => {
    setBusy(name); setError(""); setOk("")
    try { await fn() } catch (e) { setError(message(e)) }
    setBusy("")
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>AI settings</DialogTitle>
          <DialogDescription>Used only to read documents. Searching, screening and drafting work without it.</DialogDescription>
        </DialogHeader>
        <FieldGroup>
          <Field>
            <FieldLabel htmlFor="provider">Provider</FieldLabel>
            <NativeSelect id="provider" className="w-full" value={provider} onChange={(e) => {
              const n = settings.providers.find((x) => x.id === e.target.value)
              setProvider(e.target.value); setUrl(n?.custom_url ? n.url : ""); setModel(""); setModels([]); setKey(""); setOk(""); setError("")
            }}>
              <NativeSelectOption value="">Choose a provider</NativeSelectOption>
              {settings.providers.map((x) => <NativeSelectOption key={x.id} value={x.id}>{x.label}</NativeSelectOption>)}
            </NativeSelect>
          </Field>
          {p?.custom_url && (
            <Field>
              <FieldLabel htmlFor="url">Base URL</FieldLabel>
              <Input id="url" value={url} placeholder="https://example.com/v1" onChange={(e) => setUrl(e.target.value)} />
              {provider === "custom" && <FieldDescription>Any endpoint that follows the OpenAI format.</FieldDescription>}
            </Field>
          )}
          {p && (
            <>
              <Field>
                <FieldLabel htmlFor="key">API key</FieldLabel>
                <Input id="key" type="password" autoComplete="off" value={key} placeholder={saved ? "Saved. Paste a new key to replace it" : "Paste your key"} onChange={(e) => setKey(e.target.value)} />
                <FieldDescription>
                  {p.custom_url ? "Leave empty if it needs none. " : ""}Kept in a file on this computer and never shown again.
                  {saved && <Button variant="link" size="sm" className="h-auto px-1" disabled={!!busy} onClick={act("forget", async () => { onSaved(await post<Settings>("/api/settings/forget", {})); toast("Key removed") })}>Remove key</Button>}
                </FieldDescription>
              </Field>
              <Field>
                <FieldLabel htmlFor="model">Model</FieldLabel>
                <div className="flex gap-2">
                  {models.length ? (
                    <NativeSelect id="model" className="w-full min-w-0 flex-1" value={model} onChange={(e) => setModel(e.target.value)}>
                      <NativeSelectOption value="">Choose a model</NativeSelectOption>
                      {[...new Set([...(model ? [model] : []), ...models])].map((m) => <NativeSelectOption key={m} value={m}>{m}</NativeSelectOption>)}
                    </NativeSelect>
                  ) : (
                    <Input id="model" value={model} placeholder="Model name" autoComplete="off" onChange={(e) => setModel(e.target.value)} />
                  )}
                  <Button variant="outline" disabled={!!busy} onClick={act("models", async () => {
                    const r = await post<{ models: string[] }>("/api/settings/models", change)
                    if (r.models.length) setModels(r.models); else setError("No models were listed. Type the model name.")
                  })}>{busy === "models" && <Spinner />}List models</Button>
                </div>
              </Field>
            </>
          )}
          {error && <Problem>{error}</Problem>}
          {ok && <Alert><AlertDescription role="status">{ok}</AlertDescription></Alert>}
        </FieldGroup>
        <DialogFooter>
          <Button variant="outline" disabled={!p || !model || !!busy} onClick={act("test", async () => setOk((await post<{ message: string }>("/api/settings/test", change)).message))}>
            {busy === "test" && <Spinner />}Test connection
          </Button>
          <Button disabled={!p || !model || !!busy} onClick={act("save", async () => { onSaved(await post<Settings>("/api/settings", change)); toast("Settings saved"); onOpenChange(false) })}>Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
