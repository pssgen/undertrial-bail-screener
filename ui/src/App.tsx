import { useCallback, useEffect, useRef, useState } from "react"
import { ChevronRight, Download, FilePlus, MoreHorizontal, PencilLine, Scale, Settings as Gear, Table2 } from "lucide-react"
import { toast } from "sonner"
import { Problem, StatusBadge } from "@/components/bits"
import { CaseView } from "@/components/case-view"
import { DocumentDialog, type DocTarget } from "@/components/document-dialog"
import { Browse } from "@/components/browse"
import { Search } from "@/components/search"
import { SettingsDialog } from "@/components/settings-dialog"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/empty"
import { Input } from "@/components/ui/input"
import { Item, ItemActions, ItemContent, ItemDescription, ItemGroup, ItemTitle } from "@/components/ui/item"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Skeleton } from "@/components/ui/skeleton"
import { Toaster } from "@/components/ui/sonner"
import { day, get, message, post, type CaseList, type Row, type Settings, type Sources, type Status } from "@/lib/api"

const here = () => location.hash.match(/^#\/case\/(\w+)/)?.[1] ?? ""

export default function App() {
  const [list, setList] = useState<CaseList | null>(null)
  const [row, setRow] = useState<Row | null>(null)
  const [gone, setGone] = useState(false)
  const [status, setStatus] = useState("")
  const [page, setPage] = useState(1)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [sources, setSources] = useState<Sources | null>(null)
  const [error, setError] = useState("")
  const [id, setId] = useState(here())
  const [asOf, setAsOf] = useState("")
  const [searching, setSearching] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [doc, setDoc] = useState<DocTarget | null>(null)
  const register = useRef<HTMLInputElement>(null)

  const load = useCallback(async () => {
    try { setList(await get<CaseList>(`/api/cases?as_of=${asOf}&status=${status}&page=${page}`)); setError("") } catch (e) { setError(message(e)) }
  }, [asOf, status, page])
  const loadRow = useCallback(async () => {
    if (!id) return setRow(null)
    setGone(false)
    try { setRow(await get<Row>(`/api/cases/${id}?as_of=${asOf}`)) } catch { setRow(null); setGone(true) }
  }, [id, asOf])
  useEffect(() => { loadRow() }, [loadRow])
  const start = useCallback(async () => {
    try {
      const [s, src] = await Promise.all([get<Settings>("/api/settings"), get<Sources>("/api/sources")])
      setSettings(s); setSources(src)
    } catch (e) { setError(message(e)) }
  }, [])
  useEffect(() => { start() }, [start])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    const f = () => { setId(here()); setSearching(false); window.scrollTo(0, 0) }
    window.addEventListener("hashchange", f)
    return () => window.removeEventListener("hashchange", f)
  }, [])

  const open = async (x: string) => { load(); if (x === id) loadRow(); location.hash = "#/case/" + x }
  const home = async () => { load(); location.hash = "#/" }
  async function addRegister(f?: File) {
    if (!f) return
    try {
      const r = await post<{ added: number; joined: number; ignored: string[] }>("/api/register", f)
      toast(`${r.added} people added, ${r.joined} joined to existing cases`, { description: r.ignored.length ? "Columns not understood: " + r.ignored.join(", ") : undefined })
      await load()
    } catch (e) { toast.error(message(e)) }
  }
  const retry = () => { start(); load(); loadRow() }
  const filter = (v: string) => { setStatus(v); setPage(1) }
  return (
    <div className="min-h-dvh">
      <header className="border-b">
        <div className="mx-auto flex h-14 max-w-4xl items-center gap-2 px-4">
          <a href="#/" className="flex items-center gap-2 font-semibold"><Scale className="size-5" />Undertrial bail screener</a>
          <Button className="ml-auto" variant="ghost" size="sm" disabled={!settings} onClick={() => setSettingsOpen(true)}><Gear /><span className="max-sm:sr-only">AI settings</span></Button>
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-4 py-8">
        {error ? (
          <div className="flex flex-col items-start gap-3"><Problem>{error}</Problem><Button variant="outline" onClick={retry}>Try again</Button></div>
        ) : !list || !settings || !sources ? (
          <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading"><Skeleton className="h-9 w-64" /><Skeleton className="h-9 w-full" /><Skeleton className="h-40 w-full" /></div>
        ) : id && row?.case.id === id ? (
          <CaseView key={id} row={row} fields={list.fields} statuses={list.statuses} asOf={list.as_of} sources={sources} onBack={home} onChanged={() => Promise.all([load(), loadRow()])} onDocument={(source) => setDoc({ source, into: id })} />
        ) : id && !gone ? (
          <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading"><Skeleton className="h-9 w-64" /><Skeleton className="h-60 w-full" /></div>
        ) : id ? (
          <Empty><EmptyHeader><EmptyTitle>This case is no longer here</EmptyTitle><EmptyDescription>It may have been deleted.</EmptyDescription></EmptyHeader><Button variant="outline" onClick={home}>See all cases</Button></Empty>
        ) : (
          <div className="flex flex-col gap-10">
            <section className="flex flex-col gap-5">
              <div>
                <h1 className="text-2xl font-semibold tracking-tight">Find a person or case</h1>
                <p className="text-muted-foreground">Check whether someone awaiting trial in jail may already qualify for release.</p>
              </div>
              <Tabs defaultValue="search" onValueChange={() => setSearching(false)}>
                <TabsList><TabsTrigger value="search">Search</TabsTrigger><TabsTrigger value="browse">Browse by state</TabsTrigger></TabsList>
                <TabsContent value="search" className="pt-3"><Search sources={sources} onActive={setSearching} onScreened={open} onDocument={(source) => setDoc({ source })} /></TabsContent>
                <TabsContent value="browse" className="pt-3"><Browse places={sources.places} onActive={setSearching} onScreened={open} /></TabsContent>
              </Tabs>
              {!searching && (
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" onClick={() => setDoc({})}><FilePlus />Add a document</Button>
                  <Button variant="outline" onClick={async () => { try { open((await post<{ id: string }>("/api/cases", {})).id) } catch (e) { toast.error(message(e)) } }}><PencilLine />Enter by hand</Button>
                  <Button variant="outline" onClick={() => register.current?.click()}><Table2 />Import jail register</Button>
                  <input ref={register} type="file" accept=".csv" hidden aria-label="Jail register file" onChange={(e) => { addRegister(e.target.files?.[0]); e.target.value = "" }} />
                </div>
              )}
            </section>
            {!searching && (
              <section className="flex flex-col gap-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-lg font-semibold">Cases</h2>
                  {list.total > 0 && (
                    <div className="flex items-center gap-2 text-sm text-muted-foreground">
                      <label htmlFor="asof" className="max-sm:sr-only">As of</label>
                      <Input id="asof" type="date" className="h-8 w-36" value={list.as_of} onChange={(e) => setAsOf(e.target.value)} />
                      <DropdownMenu>
                        <DropdownMenuTrigger render={<Button variant="ghost" size="icon" aria-label="List actions" />}><MoreHorizontal /></DropdownMenuTrigger>
                        <DropdownMenuContent align="end"><DropdownMenuItem onClick={() => { location.href = "/api/worklist.csv?as_of=" + list.as_of }}><Download />Export list</DropdownMenuItem></DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  )}
                </div>
                {!list.total && <Empty className="border"><EmptyHeader><EmptyTitle>No cases yet</EmptyTitle><EmptyDescription>Search for a person, or add a document you already have.</EmptyDescription></EmptyHeader></Empty>}
                {list.total > 10 && (
                  <NativeSelect aria-label="Filter by result" value={status} onChange={(e) => filter(e.target.value)}>
                    <NativeSelectOption value="">All results ({list.total})</NativeSelectOption>
                    {(Object.keys(list.statuses) as Status[]).filter((s) => list.counts[s]).map((s) => <NativeSelectOption key={s} value={s}>{list.statuses[s]} ({list.counts[s]})</NativeSelectOption>)}
                  </NativeSelect>
                )}
                <ItemGroup className="gap-2">
                  {list.cases.map((r) => { const c = r.case; return (
                    <Item key={c.id} variant="outline" render={<a href={"#/case/" + c.id} />}>
                      <ItemContent className="min-w-0 basis-52">
                        <ItemTitle>{c.name || "Name missing"}</ItemTitle>
                        <ItemDescription>{[c.sections || "Charges missing", r.days_in_custody == null ? "custody dates missing" : `${r.days_in_custody} days in custody`, (["upcoming", "not_yet"] as Status[]).includes(r.status) && r.threshold_date && `from ${day(r.threshold_date)}`].filter(Boolean).join(" · ")}</ItemDescription>
                      </ItemContent>
                      <ItemActions><StatusBadge status={r.status} label={r.label} /><ChevronRight className="size-4 text-muted-foreground max-sm:hidden" /></ItemActions>
                    </Item>
                  ) })}
                </ItemGroup>
                {list.pages > 1 && (
                  <nav className="flex items-center justify-between gap-2" aria-label="Case pages">
                    <Button variant="outline" size="sm" disabled={list.page <= 1} onClick={() => setPage(list.page - 1)}>Previous</Button>
                    <span className="text-sm text-muted-foreground">Page {list.page} of {list.pages}</span>
                    <Button variant="outline" size="sm" disabled={list.page >= list.pages} onClick={() => setPage(list.page + 1)}>Next</Button>
                  </nav>
                )}
              </section>
            )}
          </div>
        )}
      </main>
      {settings && <SettingsDialog open={settingsOpen} onOpenChange={setSettingsOpen} settings={settings} onSaved={setSettings} />}
      {settings && sources && <DocumentDialog target={doc} onClose={() => setDoc(null)} manual={sources.manual} settings={settings} openSettings={() => setSettingsOpen(true)} onDone={(ids) => {
        setDoc(null)
        if (ids.length > 1) { toast(`${ids.length} accused people were added`); home() } else open(ids[0])
      }} />}
      <Toaster />
    </div>
  )
}
