"use client";

import { UsageMeter } from "@/components/agent-usage";
import type { AgentUsage } from "@/lib/pricing";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { SolarIcon } from "@/components/ui/solar-icon";
import ReactMarkdown from "react-markdown";
import { BusinessChart } from "@/components/charts/business-chart";
import { useFilters } from "@/components/layout/client-shell";
import { useSession } from "@/components/layout/session";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { ReportExport } from "@/components/ui/report-export";
import { api, type Cell, type DataRow } from "@/lib/api";
import { cn } from "@/lib/utils";

type Answer = {
  markdown: string;
  table_data: { title: string; columns: string[]; rows: Cell[][] } | null;
  chart_data: { title: string; type: "bar" | "line"; label: string; series: string[]; rows: DataRow[] } | null;
};
type Turn = { question: string; answer?: Answer };
type Conversation = { id: string; turns: Turn[] };
const ideas = ["¿Qué productos dejan más margen?", "¿Qué clientes tienen saldo vencido?", "¿Qué inventario lleva más de 60 días sin rotación?"];

function Response({ answer }: { answer: Answer }) {
  const report = useRef<HTMLDivElement>(null);
  const filters = useFilters();
  const table = answer.table_data;
  const chart = answer.chart_data;
  const keys = table?.columns.map((label, index) => ({ key: String(index), label }));
  return <Card className="grid gap-4">
    <div className="flex items-center gap-2.5">
      <span className="icon-tile"><SolarIcon name="stars" /></span>
      <h2 className="text-[15px]">Agente Estratega</h2>
    </div>
    <div ref={report} className="grid gap-4">
      <div className="prose-answer" data-report-narrative><ReactMarkdown>{answer.markdown}</ReactMarkdown></div>
      {table && keys && <div className="grid gap-2" data-report-panel={table.title}><h3>{table.title}</h3>
        <DataTable columns={keys} rows={table.rows.map((row) => Object.fromEntries(row.map((value, index) => [String(index), value])))} initialRows={8} />
      </div>}
      {chart && <div className="grid gap-2" data-report-panel={chart.title}><h3>{chart.title}</h3>
        <BusinessChart kind={chart.type} label={chart.label} rows={chart.rows} series={chart.series.map((name) => ({ key: name, name }))} />
      </div>}
    </div>
    <div className="border-t border-line pt-3">
      <ReportExport source={report} filename="kortex-estratega" title="Agente Estratega" context="" excelPath="/agent/export.xlsx"
        excelPayload={{ answer, start: filters.start, end: filters.end, warehouse: filters.warehouse || undefined,
          channel: filters.channel || undefined, source: filters.company === "operations" ? "operations" : undefined,
          company_id: filters.company && filters.company !== "operations" ? Number(filters.company) : undefined }} />
    </div>
  </Card>;
}

export default function Agent() {
  const user = useSession();
  const filters = useFilters();
  const scope = JSON.stringify([user.modules, user.can_view_margins, user.companies, user.warehouses, filters]);
  const storageKey = `kortex-history:${user.tenant?.id}:${user.id}:${scope}`;
  return <ScopedAgent key={storageKey} storageKey={storageKey} />;
}

function ScopedAgent({ storageKey }: { storageKey: string }) {
  const filters = useFilters();
  const [stored, setStored] = useState<{ key: string; values: Conversation[] }>({ key: "", values: [] });
  const [active, setActive] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [usage, setUsage] = useState<AgentUsage | null>(null);
  useEffect(() => {
    if (pending) return;
    const controller = new AbortController();
    const refresh = () => {
      api<AgentUsage>("/agent/usage", { signal: controller.signal }).then(setUsage)
        .catch(() => { if (!controller.signal.aborted) setUsage(null); });
    };
    refresh();
    window.addEventListener("focus", refresh);
    return () => { controller.abort(); window.removeEventListener("focus", refresh); };
  }, [pending]);
  const [error, setError] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const [unsaved, setUnsaved] = useState<Turn[]>([]);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const conversations = stored.key === storageKey ? stored.values : [];
  const turns = active ? (conversations.find((item) => item.id === active)?.turns ?? unsaved) : [];

  useEffect(() => {
    let values: Conversation[] = [];
    try { values = JSON.parse(sessionStorage.getItem(storageKey) ?? "[]") as Conversation[]; }
    catch { /* El historial se puede reconstruir al consultar. */ }
    setStored({ key: storageKey, values });
  }, [storageKey]);
  useEffect(() => { if (pending || turns.length) end.current?.scrollIntoView({ block: "nearest" }); }, [pending, turns.length]);

  async function ask(question: string) {
    const message = question.trim();
    if (!message || pending) return;
    const conversationId = active ?? crypto.randomUUID();
    setActive(conversationId);
    setError("");
    setPending(conversationId);
    setText("");
    setUnsaved([...turns, { question: message }]);
    try {
      const history = turns.filter((turn) => turn.answer).slice(-6).flatMap((turn) => [
        { role: "user", content: turn.question }, { role: "assistant", content: turn.answer!.markdown.slice(0, 2500) },
      ]);
      const answer = await api<Answer>("/agent/chat", { method: "POST", body: JSON.stringify({
        message, history, start: filters.start, end: filters.end, warehouse: filters.warehouse || undefined,
        channel: filters.channel || undefined, source: filters.company === "operations" ? "operations" : undefined,
        company_id: filters.company && filters.company !== "operations" ? Number(filters.company) : undefined,
      }) });
      const values = [{ id: conversationId, turns: [...turns, { question: message, answer }] },
        ...conversations.filter((item) => item.id !== conversationId)].slice(0, 20);
      setStored({ key: storageKey, values });
      try { sessionStorage.setItem(storageKey, JSON.stringify(values)); } catch { /* El historial sigue disponible en memoria. */ }
    } catch (issue) {
      setError(issue instanceof Error ? issue.message : "No se pudo completar la consulta.");
      setText(message);
      setUnsaved([]);
    } finally {
      setPending(null);
    }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void ask(text);
  }
  function reset() {
    setActive(null);
    setUnsaved([]);
    setText("");
    setError("");
    setShowHistory(false);
    input.current?.focus();
  }
  const displayed = pending ? unsaved : turns;
  return <main className="workspace flex min-h-[calc(100dvh-71px)] flex-col">
    <div className="relative mx-auto w-full max-w-[850px]">
      <div className="flex items-center justify-between gap-3">
        <Button variant="outline" aria-expanded={showHistory} aria-controls="query-history" onClick={() => setShowHistory(!showHistory)}><SolarIcon name="clock-circle" /> Historial</Button>
        <Button variant="ghost" disabled={!!pending} onClick={reset}><SolarIcon name="add-circle" /> Nueva consulta</Button>
      </div>
      {showHistory && <Card className="absolute top-12 left-0 z-10 grid w-[285px] max-w-full gap-2 p-4" id="query-history">
        <h2 className="text-[15px]">Historial de Consultas</h2>
        {!conversations.length && <p className="text-xs text-muted">Todavía no hay consultas guardadas en esta sesión.</p>}
        {conversations.map((item) => <button type="button" key={item.id} disabled={!!pending}
          className={cn("truncate rounded-lg px-2 py-2 text-left text-xs hover:bg-canvas", active === item.id && "bg-brand-soft text-primary")}
          onClick={() => { setActive(item.id); setShowHistory(false); setError(""); setUnsaved([]); }}>{item.turns[0]?.question}</button>)}
      </Card>}
    </div>
    <div className="mx-auto flex w-full max-w-[850px] flex-1 flex-col gap-5 py-6" aria-live="polite">
      {!displayed.length && <div className="my-auto grid justify-items-center gap-3 py-10 text-center">
        <span className="icon-tile size-12"><SolarIcon name="stars" /></span>
        <h2 className="text-2xl">¿Qué quieres analizar?</h2>
        <p className="max-w-sm text-muted">Consulta tus ventas, cartera e inventario y explora los resultados en tablas y gráficas.</p>
      </div>}
      {displayed.map((turn, index) => <div key={index} className="grid gap-4">
        <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-primary px-4 py-3 text-white">{turn.question}</div>
        {turn.answer && <Response answer={turn.answer} />}
      </div>)}
      {pending && <Card aria-busy="true"><p className="text-muted">Consultando los datos de tu empresa…</p></Card>}
      {error && <p className="notice-error" role="alert">{error}</p>}
      <div ref={end} />
    </div>
    <section className="sticky bottom-0 mx-auto grid w-full max-w-[850px] gap-3 bg-canvas pb-3 pt-2">
      <div className="flex flex-wrap gap-2">{ideas.map((idea) => <button type="button" key={idea} disabled={!!pending}
        className="pill bg-white text-primary hover:bg-brand-soft disabled:opacity-50" onClick={() => void ask(idea)}>{idea}</button>)}</div>
      {usage && <UsageMeter usage={usage} />}
      <form onSubmit={submit} className="card flex items-end gap-3 p-2.5">
        <textarea ref={input} aria-label="Pregunta para el Agente Estratega" placeholder="Pregunta sobre los datos de tu empresa…"
          rows={2} maxLength={2500} value={text} onChange={(event) => setText(event.target.value)}
          className="min-w-0 flex-1 resize-y rounded-lg px-2 py-2 text-sm placeholder:text-muted"
          onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void ask(text); } }} />
        <Button type="submit" className="size-10 px-0" aria-label="Enviar pregunta" disabled={!!pending || !text.trim()}><SolarIcon name="arrow-up" /></Button>
      </form>
    </section>
  </main>;
}
