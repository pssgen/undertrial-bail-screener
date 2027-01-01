import { AlertCircle, ExternalLink } from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { HINTS, YES_NO, type Status } from "@/lib/api"

export function StatusBadge({ status, label }: { status: Status; label: string }) {
  const v = status === "overdue" ? "destructive" : status === "likely" ? "default" : status === "arguable" ? "secondary" : "outline"
  return <Badge variant={v}>{label}</Badge>
}

export function Problem({ children }: { children: React.ReactNode }) {
  return (
    <Alert variant="destructive">
      <AlertCircle />
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  )
}

export function Link({ href, children }: { href: string; children: React.ReactNode }) {
  if (!/^https:\/\//.test(href)) return <>{children}</>
  return (
    <a href={href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 underline underline-offset-4 hover:text-foreground">
      {children}
      <ExternalLink className="size-3" aria-label="opens in a new tab" />
    </a>
  )
}

export function FactInput({ field, value, onChange, id }: { field: string; value: string; onChange: (v: string) => void; id: string }) {
  if (!YES_NO.includes(field)) return <Input id={id} value={value} placeholder={HINTS[field]} autoComplete="off" onChange={(e) => onChange(e.target.value)} />
  const v = /^(y|true|1)/i.test(value) ? "yes" : /^(n|false|0)/i.test(value) ? "no" : ""
  return (
    <NativeSelect id={id} className="w-full" value={v} onChange={(e) => onChange(e.target.value)}>
      <NativeSelectOption value="">Not known</NativeSelectOption>
      <NativeSelectOption value="yes">Yes</NativeSelectOption>
      <NativeSelectOption value="no">No</NativeSelectOption>
    </NativeSelect>
  )
}
