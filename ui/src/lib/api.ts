export type Status = "overdue" | "likely" | "arguable" | "not_sure" | "upcoming" | "not_yet" | "other_route"
export type Evidence = { quote: string; page: number | null; problem: string; rejected?: string; source?: string; url?: string; date?: string; confirmed?: string }
export type Order = { date: string; judge: string; outcome: string }
export type CourtRecord = {
  id?: string; title: string; case_number: string; court: string; cnr: string; registered: string; orders: Order[]; outcome: string
  latest: string; retrieved: string; url: string; dataset_url: string; source: string; first_party?: string; accused?: string; second_party?: string; next_hearing?: string
}
export type Case = Record<string, string> & {
  evidence?: Record<string, Evidence>; unconfirmed?: string[]; conflicts?: Record<string, string[]>; reader_notes?: string[]; records?: CourtRecord[]
}
export type Finding = {
  route: string; status: Status; title: string; rule: string; steps: string[]; needs: string[]; points: string[]; threshold_date: string | null
}
export type Row = { case: Case; result: { status: Status; label: string; findings: Finding[]; days_in_custody: number | null } }
export type CaseList = { as_of: string; statuses: Record<Status, string>; fields: string[]; counts: Record<Status, number>; total: number; page: number; pages: number; cases: Listing[] }
export type Listing = { case: { id: string; name: string; sections: string }; status: Status; label: string; days_in_custody: number | null; threshold_date: string | null }
export type Found = { results: CourtRecord[]; more: number; capped: boolean; left_out: { not_criminal: number; protected: number }; searched: string; failed: string[]; stopped: boolean }
export type Progress = { done: number; total: number; now: string; results: CourtRecord[] }
export type Manual = { id: string; label: string; url: string; why: string; by: string[]; how: string }
export type Sources = { courts: Record<string, string>; manual: Manual[]; first: Record<string, string[]>; places: Place[] }
export type Place = { name: string; court: string; bail: boolean; note: string }
export type Listed = { results: CourtRecord[]; total: number; page: number; pages: number; hidden: number; found: number; usual: number; court: string; note: string; newest: string; searched: string }
export type Settings = {
  providers: { id: string; label: string; url: string; custom_url: boolean }[]
  provider: string; model: string; base_url: string; has_key: boolean; ready: boolean; destination: string
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response
  try {
    r = await fetch(path, init)
  } catch {
    throw new Error("The app is not running. Start it again, then reload this page.")
  }
  const body = await r.json().catch(() => ({ error: "Something went wrong. Try again." }))
  if (!r.ok) throw new Error(body.error)
  return body
}
export const get = <T,>(path: string) => call<T>(path)
export const post = <T,>(path: string, body: unknown) =>
  call<T>(path, { method: "POST", headers: { "X-Screener": "1" }, body: body instanceof Blob ? body : JSON.stringify(body ?? {}) })

export const day = (s?: string | null) =>
  s ? new Date(s + "T00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : ""
export const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

export const LABELS: Record<string, string> = {
  name: "Name", father_name: "Father's or spouse's name", prisoner_id: "Prisoner number", prison: "Jail", court: "Court", case_number: "Case number",
  fir_number: "FIR number", fir_date: "FIR date", police_station: "Police station", district: "District", state: "State", sections: "Sections charged",
  arrest_date: "Date of arrest", remand_date: "Date of first remand", out_of_custody: "Periods out of custody", chargesheet_filed: "Charge sheet filed?",
  chargesheet_date: "Charge sheet date", prior_conviction: "Ever convicted before?", other_cases: "Other cases pending?",
  accused_delay_days: "Days of delay caused by the accused", bail_granted_date: "Date bail was granted", lawyer_max: "Maximum sentence, entered by lawyer", notes: "Notes",
}
export const HINTS: Record<string, string> = {
  sections: "457, 380 IPC", arrest_date: "dd/mm/yyyy", remand_date: "dd/mm/yyyy", fir_date: "dd/mm/yyyy", chargesheet_date: "dd/mm/yyyy",
  bail_granted_date: "dd/mm/yyyy", out_of_custody: "01/02/2024 to 15/03/2024", lawyer_max: "60 Excise Act = 3y", fir_number: "412/2025",
}
export const YES_NO = ["chargesheet_filed", "prior_conviction", "other_cases"]
export const CAN_DRAFT: Status[] = ["overdue", "likely", "arguable"]
