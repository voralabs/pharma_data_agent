import { useEffect, useMemo, useRef, useState, type ReactNode, type Ref } from "react";
import ReactECharts from "echarts-for-react";
import { flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Copy,
  Eye,
  MessageSquarePlus,
  PanelRightClose,
  PanelRightOpen,
  ScrollText,
  Send,
  Square,
} from "lucide-react";
import ReactMarkdown from "react-markdown";

import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { createSession, fetchDatasets, fetchHealth, streamTurn } from "@/lib/api";
import type {
  Artifact,
  ArtifactChartCandidate,
  ArtifactExport,
  ArtifactTable,
  ChatMessage,
  DatasetMetadata,
  SseEnvelope,
  TurnCompletedPayload,
  TurnEvent,
} from "@/lib/types";
import { cn } from "@/lib/utils";

type InspectorTab = "artifacts" | "execution" | "data";
type ComposerMode = "landing" | "docked-collapsed" | "docked-expanded";

interface InspectorSelection {
  messageId?: string;
  tab: InspectorTab;
}

interface ArtifactEntry {
  key: string;
  domId: string;
  messageId: string;
  responseNumber: number;
  type: Artifact["type"];
  typeLabel: string;
  title: string;
  isCurrent: boolean;
}

interface LiveTurnState {
  question: string;
  statusMessage: string;
  events: TurnEvent[];
  artifacts: Artifact[];
  startedAt: number;
  turnNumber?: number;
}

function createMessageId(prefix: string) {
  return `${prefix}-${crypto.randomUUID()}`;
}

function artifactTypeLabel(type: Artifact["type"]) {
  switch (type) {
    case "table":
      return "Table";
    case "chart_candidate":
      return "Chart";
    case "export":
      return "Export";
    default:
      return "Artifact";
  }
}

function artifactDomId(messageId: string, artifactId: string) {
  return `artifact-${messageId}-${artifactId}`;
}

function buildChartOption(artifact: ArtifactChartCandidate) {
  const xData = artifact.rows.map((row) => String(row[artifact.x_key] ?? ""));
  const palette = ["#2563eb", "#0f766e", "#ea580c"];
  const singleSeries = artifact.series.length === 1;

  return {
    backgroundColor: "transparent",
    animationDuration: 420,
    tooltip: {
      trigger: artifact.chart_type === "line" ? "axis" : "item",
      backgroundColor: "rgba(15, 23, 42, 0.92)",
      borderWidth: 0,
      textStyle: {
        color: "#f8fafc",
        fontSize: 12,
      },
      padding: [10, 12],
      extraCssText: "border-radius: 12px; box-shadow: 0 16px 40px rgba(15,23,42,0.24);",
    },
    grid: {
      left: 18,
      right: 18,
      top: singleSeries ? 26 : 42,
      bottom: 18,
      containLabel: true,
    },
    xAxis: {
      type: "category",
      data: xData,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: "#d9e1ea" } },
      axisLabel: {
        color: "#64748b",
        fontSize: 12,
        margin: 10,
      },
    },
    yAxis: {
      type: "value",
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: "#edf2f7", type: "dashed" } },
      axisLabel: {
        color: "#64748b",
        fontSize: 12,
        margin: 10,
      },
    },
    legend: singleSeries
      ? undefined
      : {
          top: 0,
          itemWidth: 10,
          itemHeight: 10,
          icon: "circle",
          textStyle: { color: "#475569", fontSize: 12 },
        },
    series: artifact.series.map((seriesName, index) => {
      const color = palette[index] ?? "#475569";
      const values = artifact.rows.map((row) => Number(row[seriesName] ?? 0));
      return {
        name: seriesName,
        type: artifact.chart_type,
        smooth: artifact.chart_type === "line",
        symbol: artifact.chart_type === "line" ? "circle" : undefined,
        symbolSize: artifact.chart_type === "line" ? 7 : undefined,
        showSymbol: artifact.chart_type === "line",
        barMaxWidth: artifact.chart_type === "bar" ? 34 : undefined,
        itemStyle:
          artifact.chart_type === "bar"
            ? {
                color,
                borderRadius: [8, 8, 0, 0],
              }
            : {
                color,
                borderColor: "#ffffff",
                borderWidth: 2,
              },
        lineStyle:
          artifact.chart_type === "line"
            ? {
                color,
                width: 3,
              }
            : undefined,
        areaStyle:
          artifact.chart_type === "line"
            ? {
                color: {
                  type: "linear",
                  x: 0,
                  y: 0,
                  x2: 0,
                  y2: 1,
                  colorStops: [
                    { offset: 0, color: `${color}26` },
                    { offset: 1, color: `${color}05` },
                  ],
                },
              }
            : undefined,
        emphasis: {
          focus: "series",
        },
        data: values,
      };
    }),
  };
}

function MessageComposer({
  value,
  onChange,
  onSubmit,
  onStop,
  disabled,
  isRunning,
  mode,
  onFocus,
}: {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  disabled: boolean;
  isRunning: boolean;
  mode: ComposerMode;
  onFocus: () => void;
}) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    textarea.style.height = "0px";
    const nextHeight = Math.min(Math.max(textarea.scrollHeight, 24), 160);
    textarea.style.height = `${nextHeight}px`;
    textarea.style.overflowY = textarea.scrollHeight > 160 ? "auto" : "hidden";
  }, [value, mode]);

  return (
    <div className={cn("workspace-surface workspace-composer", `workspace-composer-${mode}`)}>
      <div className="workspace-composer-row">
        <textarea
          ref={textareaRef}
          rows={1}
          className="workspace-textarea"
          placeholder="Ask about brand performance, data access, call plan cycles, or cross-brand comparisons."
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onFocus={onFocus}
          onClick={onFocus}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              if (isRunning) {
                onStop();
              } else {
                onSubmit();
              }
            }
          }}
        />
        <div className="workspace-composer-action-slot">
          {isRunning ? (
            <Button className="workspace-stop-button" onClick={onStop}>
              <Square className="size-4" />
              <span>Stop</span>
            </Button>
          ) : (
            <Button className="workspace-primary-button" disabled={disabled || !value.trim()} onClick={onSubmit}>
              <Send className="size-4" />
              <span>Send</span>
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

function EmptyState({
  composer,
  onComposerChange,
  onSubmit,
  onStop,
  isRunning,
  onSuggestion,
}: {
  composer: string;
  onComposerChange: (value: string) => void;
  onSubmit: () => void;
  onStop: () => void;
  isRunning: boolean;
  onSuggestion: (prompt: string) => void;
}) {
  const suggestions = [
    "Compare Dexavir TRx in Q4 2025 vs Q3 2025.",
    "What is the latest call plan cycle available?",
    "Show Nabinix digital engagement trends by month.",
    "What data do you have access to?",
  ];

  return (
    <section className="empty-state">
      <div className="empty-state-body">
        <h1 className="empty-state-title">Explore Data</h1>
        <div className="landing-composer-shell">
          <MessageComposer
            value={composer}
            onChange={onComposerChange}
            onSubmit={onSubmit}
            onStop={onStop}
            disabled={isRunning}
            isRunning={isRunning}
            mode="landing"
            onFocus={() => {}}
          />
        </div>
        <div className="suggestion-row">
          {suggestions.map((suggestion) => (
            <button key={suggestion} className="suggestion-chip" onClick={() => onSuggestion(suggestion)} type="button">
              {suggestion}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}

function DataTable({ artifact }: { artifact: ArtifactTable }) {
  const columns = useMemo(
    () => artifact.columns.map((column) => ({ accessorKey: column, header: column })),
    [artifact.columns],
  );
  const table = useReactTable({
    data: artifact.rows,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  return (
    <div className="table-shell">
      <div className="overflow-x-auto">
        <table className="table-grid">
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => (
                  <th key={header.id}>
                    {header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id}>
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id}>{String(cell.getValue() ?? "-")}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {artifact.truncated ? <div className="table-footnote">Preview truncated in the conversation view.</div> : null}
    </div>
  );
}

function ChartView({ artifact }: { artifact: ArtifactChartCandidate }) {
  const option = useMemo(() => buildChartOption(artifact), [artifact]);
  return <ReactECharts option={option} style={{ height: 320 }} />;
}

function ExportSummary({ artifact }: { artifact: ArtifactExport }) {
  return (
    <dl className="export-grid">
      <div>
        <dt>Path</dt>
        <dd>{artifact.path}</dd>
      </div>
      <div>
        <dt>Rows in query</dt>
        <dd>{artifact.row_count}</dd>
      </div>
      <div>
        <dt>Rows exported</dt>
        <dd>{artifact.exported_rows}</dd>
      </div>
      <div>
        <dt>Truncated</dt>
        <dd>{artifact.truncated ? "Yes" : "No"}</dd>
      </div>
    </dl>
  );
}

function ExecutionList({
  messages,
  selectedMessageId,
  liveTurn,
}: {
  messages: ChatMessage[];
  selectedMessageId: string;
  liveTurn: LiveTurnState | null;
}) {
  const [expandedIds, setExpandedIds] = useState<string[]>([]);

  useEffect(() => {
    if (!messages.length && !liveTurn) {
      setExpandedIds([]);
      return;
    }

    const preferredId =
      (liveTurn
        ? "live-turn"
        : (selectedMessageId && messages.some((message) => message.id === selectedMessageId) ? selectedMessageId : undefined) ??
          messages[messages.length - 1]?.id);

    if (!preferredId) {
      return;
    }

    setExpandedIds((current) => (current.includes(preferredId) ? current : [preferredId, ...current]));
  }, [liveTurn, messages, selectedMessageId]);

  if (!messages.length && !liveTurn) {
    return <div className="artifact-empty">No execution events captured for this conversation yet.</div>;
  }

  const renderEventGroup = ({
    groupId,
    title,
    events,
    meta,
    isLive = false,
  }: {
    groupId: string;
    title: string;
    events: TurnEvent[];
    meta: ReactNode;
    isLive?: boolean;
  }) => {
    const expanded = expandedIds.includes(groupId);

    return (
      <section key={groupId} className={cn("execution-response-group", isLive ? "execution-response-group-live" : undefined)}>
        <button
          className="execution-response-toggle"
          onClick={() =>
            setExpandedIds((current) =>
              current.includes(groupId) ? current.filter((entry) => entry !== groupId) : [groupId, ...current],
            )
          }
          type="button"
          aria-expanded={expanded}
        >
          <div className="execution-response-copy">
            <div className="execution-response-title">{title}</div>
            <div className="execution-response-meta">{meta}</div>
          </div>
          {expanded ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
        </button>
        {expanded ? (
          events.length ? (
            <div className="execution-response-events">
              {isLive && liveTurn?.statusMessage ? (
                <div className="live-status-row">
                  <span className="live-status-icon" aria-hidden="true" />
                  <span className="live-status-text">{liveTurn.statusMessage}</span>
                </div>
              ) : null}
              {events.map((event, eventIndex) => (
                <div key={`${groupId}-${eventIndex}-${event.kind}`} className="execution-item">
                  <div className="execution-kind">{event.kind.replaceAll("_", " ")}</div>
                  <div className="execution-line">{event.line}</div>
                </div>
              ))}
            </div>
          ) : isLive && liveTurn?.statusMessage ? (
            <div className="execution-response-events">
              <div className="live-status-row">
                <span className="live-status-icon" aria-hidden="true" />
                <span className="live-status-text">{liveTurn.statusMessage}</span>
              </div>
            </div>
          ) : (
            <div className="execution-response-empty">No execution events were captured for this response.</div>
          )
        ) : null}
      </section>
    );
  };

  return (
    <div className="execution-list">
      {liveTurn
        ? renderEventGroup({
            groupId: "live-turn",
            title: liveTurn.turnNumber ? `Response ${liveTurn.turnNumber} in progress` : "Current response",
            events: liveTurn.events,
            meta: (
              <>
                <span>{liveTurn.events.length} steps</span>
                {liveTurn.statusMessage ? <span>live</span> : null}
              </>
            ),
            isLive: true,
          })
        : null}
      {messages
        .map((message, index) => ({
          message,
          responseNumber: index + 1,
        }))
        .slice()
        .reverse()
        .map(({ message, responseNumber }) => {
          const events = message.events ?? [];
          return renderEventGroup({
            groupId: message.id,
            title: `Response ${responseNumber}`,
            events,
            meta: (
              <>
                <span>{events.length} steps</span>
                {typeof message.durationSeconds === "number" ? <span>{message.durationSeconds.toFixed(1)}s</span> : null}
              </>
            ),
          });
        })}
    </div>
  );
}

function DatasetList({ datasets }: { datasets: DatasetMetadata[] }) {
  const [expandedIds, setExpandedIds] = useState<string[]>([]);

  if (!datasets.length) {
    return <div className="artifact-empty">Dataset metadata is not available yet.</div>;
  }

  return (
    <div className="dataset-list">
      {datasets.map((dataset) => {
        const expanded = expandedIds.includes(dataset.id);
        return (
          <section key={dataset.id} className="dataset-item">
            <button
              className="dataset-toggle"
              onClick={() =>
                setExpandedIds((current) =>
                  current.includes(dataset.id)
                    ? current.filter((entry) => entry !== dataset.id)
                    : [...current, dataset.id],
                )
              }
              type="button"
              aria-expanded={expanded}
            >
              <div className="dataset-toggle-copy">
                <div className="dataset-name">{dataset.label}</div>
                <div className="dataset-grain">{dataset.data_granularity}</div>
              </div>
              {expanded ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
            </button>
            {expanded ? (
              <div className="dataset-details">
                <p className="dataset-description">{dataset.description}</p>
                {dataset.business_purpose.length ? (
                  <div className="dataset-detail-block">
                    <div className="dataset-detail-title">Business purpose</div>
                    <ul className="dataset-detail-list">
                      {dataset.business_purpose.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {dataset.dataset_origin.length ? (
                  <div className="dataset-detail-block">
                    <div className="dataset-detail-title">Dataset origin</div>
                    <ul className="dataset-detail-list">
                      {dataset.dataset_origin.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {dataset.refresh_cadence.length ? (
                  <div className="dataset-detail-block">
                    <div className="dataset-detail-title">Refresh cadence</div>
                    <ul className="dataset-detail-list">
                      {dataset.refresh_cadence.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </div>
            ) : null}
          </section>
        );
      })}
    </div>
  );
}

function AssistantArtifacts({
  message,
  focusedArtifactKey,
}: {
  message: ChatMessage;
  focusedArtifactKey: string | null;
}) {
  const artifacts = message.artifacts ?? [];

  if (!artifacts.length) {
    return null;
  }

  return (
    <div className="assistant-artifacts">
      {artifacts.map((artifact) => {
        const domId = artifactDomId(message.id, artifact.id);
        const isFocused = focusedArtifactKey === `${message.id}:${artifact.id}`;

        return (
          <section
            key={artifact.id}
            id={domId}
            className={cn("inline-artifact", isFocused ? "inline-artifact-focused" : undefined, artifact.type === "chart_candidate" ? "inline-artifact-chart" : undefined)}
          >
            <div className="inline-artifact-header">
              <div>
                <div className="inline-artifact-title">{artifact.title}</div>
                <div className="inline-artifact-meta">{artifactTypeLabel(artifact.type)}</div>
              </div>
            </div>
            {artifact.type === "table" ? <DataTable artifact={artifact} /> : null}
            {artifact.type === "chart_candidate" ? <ChartView artifact={artifact} /> : null}
            {artifact.type === "export" ? <ExportSummary artifact={artifact} /> : null}
          </section>
        );
      })}
    </div>
  );
}

function ResponseActions({
  onInspect,
  onViewExecution,
  onCopy,
  durationSeconds,
}: {
  onInspect: () => void;
  onViewExecution: () => void;
  onCopy: () => void;
  durationSeconds?: number;
}) {
  return (
    <div className="message-meta">
      <div className="message-meta-actions">
        <button className="message-icon-action" onClick={onInspect} type="button" aria-label="Inspect artifacts" title="Inspect artifacts">
          <Eye className="size-4" />
        </button>
        <button
          className="message-icon-action"
          onClick={onViewExecution}
          type="button"
          aria-label="View execution details"
          title="View execution details"
        >
          <ScrollText className="size-4" />
        </button>
        <button className="message-icon-action" onClick={onCopy} type="button" aria-label="Copy response" title="Copy response">
          <Copy className="size-4" />
        </button>
      </div>
      {typeof durationSeconds === "number" ? <span>{durationSeconds.toFixed(1)}s</span> : null}
    </div>
  );
}

function ConversationView({
  messages,
  selectedMessageId,
  onOpenInspector,
  onCopyMessage,
  liveStatus,
  isRunning,
  endRef,
  focusedArtifactKey,
}: {
  messages: ChatMessage[];
  selectedMessageId: string;
  onOpenInspector: (messageId: string, tab: InspectorTab) => void;
  onCopyMessage: (message: ChatMessage) => void;
  liveStatus: string;
  isRunning: boolean;
  endRef: Ref<HTMLDivElement>;
  focusedArtifactKey: string | null;
}) {
  return (
    <section className="conversation-shell">
      <div className="conversation-thread">
        {messages.map((message) => (
          <article key={message.id} className={cn("message-row", message.role === "user" ? "message-row-user" : "message-row-assistant")}>
            <div
              className={cn(
                "message-bubble",
                message.role === "user" ? "message-bubble-user" : "message-bubble-assistant",
                selectedMessageId === message.id ? "message-bubble-selected" : undefined,
              )}
            >
              {message.error ? <div className="message-label">System</div> : null}
              <div className="message-content prose max-w-none prose-p:my-2 prose-li:my-1 prose-headings:mb-2 prose-headings:mt-6 prose-strong:text-slate-950">
                <ReactMarkdown>{message.content}</ReactMarkdown>
              </div>
              {message.warnings?.length ? (
                <div className="warning-block">
                  <div className="warning-title">
                    <AlertTriangle className="size-4" /> Validation notes
                  </div>
                  <ul>
                    {message.warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {message.role === "assistant" && !message.error ? (
                <AssistantArtifacts message={message} focusedArtifactKey={focusedArtifactKey} />
              ) : null}
              {message.role === "assistant" && !message.error ? (
                <ResponseActions
                  onInspect={() => onOpenInspector(message.id, "artifacts")}
                  onViewExecution={() => onOpenInspector(message.id, "execution")}
                  onCopy={() => onCopyMessage(message)}
                  durationSeconds={message.durationSeconds}
                />
              ) : null}
            </div>
          </article>
        ))}

        {isRunning ? (
          <article className="message-row message-row-assistant">
            <div className="message-bubble message-bubble-assistant message-bubble-pending">
              <div className="live-status-row live-status-row-chat">
                <span className="live-status-icon" aria-hidden="true" />
                <span className="live-status-text">{liveStatus}</span>
              </div>
            </div>
          </article>
        ) : null}
        <div ref={endRef} className="conversation-end-sentinel" />
      </div>
    </section>
  );
}

function InspectorPanel({
  messages,
  message,
  selection,
  onTabChange,
  onClose,
  datasets,
  artifactEntries,
  onArtifactSelect,
  liveTurn,
}: {
  messages: ChatMessage[];
  message: ChatMessage | null;
  selection: InspectorSelection | null;
  onTabChange: (tab: InspectorTab) => void;
  onClose: () => void;
  datasets: DatasetMetadata[];
  artifactEntries: ArtifactEntry[];
  onArtifactSelect: (entry: ArtifactEntry) => void;
  liveTurn: LiveTurnState | null;
}) {
  const activeTab = selection?.tab ?? "artifacts";
  const selectedExecutionMessageId = selection?.messageId ?? message?.id ?? "";

  return (
    <aside className="inspector-shell inspector-shell-inline">
      <div className="inspector-header">
        <h2 className="inspector-title">Work Studio</h2>
        <button className="icon-button" onClick={onClose} type="button" aria-label="Close inspector">
          <PanelRightClose className="size-4" />
        </button>
      </div>

      <Tabs value={activeTab} onValueChange={(value) => onTabChange(value as InspectorTab)} className="flex min-h-0 flex-1 flex-col">
        <TabsList className="inspector-tabs grid w-full grid-cols-3">
          <TabsTrigger value="execution" className="inspector-tab-trigger">Execution</TabsTrigger>
          <TabsTrigger value="artifacts" className="inspector-tab-trigger">Artifacts</TabsTrigger>
          <TabsTrigger value="data" className="inspector-tab-trigger">Data</TabsTrigger>
        </TabsList>

        <TabsContent value="execution" className="inspector-content">
          {!messages.length && !liveTurn ? <div className="artifact-empty">Select an answer to inspect execution details.</div> : <ExecutionList messages={messages} selectedMessageId={selectedExecutionMessageId} liveTurn={liveTurn} />}
        </TabsContent>

        <TabsContent value="artifacts" className="inspector-content">
          {artifactEntries.length ? (
            <div className="artifact-history-list">
              {artifactEntries.map((entry) => (
                <button
                  key={entry.key}
                  className={cn("artifact-history-item", !entry.isCurrent ? "artifact-history-item-muted" : undefined)}
                  onClick={() => onArtifactSelect(entry)}
                  type="button"
                >
                  <div className="artifact-history-meta">
                    <span>Response {entry.responseNumber}</span>
                    <span>{entry.typeLabel}</span>
                  </div>
                  <div className="artifact-history-title">{entry.title}</div>
                </button>
              ))}
            </div>
          ) : (
            <div className="artifact-empty">No artifacts have been generated in this conversation yet.</div>
          )}
        </TabsContent>

        <TabsContent value="data" className="inspector-content">
          <p className="inspector-intro">Here's a list of datasets that are accessible to this application:</p>
          <DatasetList datasets={datasets} />
        </TabsContent>
      </Tabs>
    </aside>
  );
}

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState<string>("");
  const [selectedMessageId, setSelectedMessageId] = useState<string>("");
  const [composer, setComposer] = useState("");
  const [composerMode, setComposerMode] = useState<ComposerMode>("landing");
  const [datasets, setDatasets] = useState<DatasetMetadata[]>([]);
  const [, setHealth] = useState<{ status: "checking" | "ready" | "error"; message: string }>({
    status: "checking",
    message: "Checking backend",
  });
  const [isRunning, setIsRunning] = useState(false);
  const [liveStatus, setLiveStatus] = useState("Waiting for your next question.");
  const [liveTurn, setLiveTurn] = useState<LiveTurnState | null>(null);
  const [inspector, setInspector] = useState<InspectorSelection | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [allowInlineInspector, setAllowInlineInspector] = useState(() =>
    typeof window === "undefined" ? true : window.innerWidth >= 1240,
  );
  const [focusedArtifactKey, setFocusedArtifactKey] = useState<string | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const conversationEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleResize = () => {
      setAllowInlineInspector(window.innerWidth >= 1240);
    };

    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  useEffect(() => {
    const boot = async () => {
      try {
        await fetchHealth();
        const [session, datasetMetadata] = await Promise.all([
          createSession(),
          fetchDatasets().catch(() => [] as DatasetMetadata[]),
        ]);
        setSessionId(session.session_id);
        setDatasets(datasetMetadata);
        setMessages([]);
        setSelectedMessageId("");
        setInspector(null);
        setLiveTurn(null);
        setComposerMode("landing");
        setHealth({ status: "ready", message: "Backend online" });
      } catch (error) {
        setHealth({
          status: "error",
          message: error instanceof Error ? error.message : "Backend unavailable",
        });
      }
    };
    void boot();
  }, []);

  const assistantMessages = useMemo(
    () => messages.filter((message) => message.role === "assistant" && !message.error),
    [messages],
  );
  const executionMessages = useMemo(
    () => messages.filter((message) => message.role === "assistant"),
    [messages],
  );
  const selectedAssistant = useMemo(() => {
    if (!assistantMessages.length) {
      return null;
    }
    return (
      assistantMessages.find((message) => message.id === selectedMessageId) ??
      assistantMessages[assistantMessages.length - 1] ??
      null
    );
  }, [assistantMessages, selectedMessageId]);
  const inspectorMessage = useMemo(() => {
    if (!inspector?.messageId) {
      return selectedAssistant;
    }
    return assistantMessages.find((message) => message.id === inspector.messageId) ?? selectedAssistant;
  }, [assistantMessages, inspector, selectedAssistant]);
  const hasConversation = messages.length > 0;
  const showInlineInspector = hasConversation && inspectorOpen && allowInlineInspector;

  const artifactEntries = useMemo<ArtifactEntry[]>(() => {
    const latestResponseNumber = assistantMessages.length;
    return assistantMessages
      .flatMap((message, index) => {
        const responseNumber = index + 1;
        return (message.artifacts ?? []).map((artifact) => ({
          key: `${message.id}:${artifact.id}`,
          domId: artifactDomId(message.id, artifact.id),
          messageId: message.id,
          responseNumber,
          type: artifact.type,
          typeLabel: artifactTypeLabel(artifact.type),
          title: artifact.title,
          isCurrent: responseNumber === latestResponseNumber,
        }));
      })
      .sort((a, b) => {
        if (a.responseNumber !== b.responseNumber) {
          return b.responseNumber - a.responseNumber;
        }
        return a.title.localeCompare(b.title);
      });
  }, [assistantMessages]);

  useEffect(() => {
    if (!hasConversation) {
      return;
    }
    const animation = window.requestAnimationFrame(() => {
      conversationEndRef.current?.scrollIntoView({ block: "end", behavior: isRunning ? "auto" : "smooth" });
    });
    return () => window.cancelAnimationFrame(animation);
  }, [hasConversation, isRunning, liveStatus, messages.length]);

  useEffect(() => {
    if (!focusedArtifactKey) {
      return;
    }
    const timer = window.setTimeout(() => setFocusedArtifactKey(null), 2200);
    return () => window.clearTimeout(timer);
  }, [focusedArtifactKey]);

  const createFreshSession = async () => {
    const session = await createSession();
    setSessionId(session.session_id);
    return session.session_id;
  };

  const ensureSession = async () => {
    if (sessionId) {
      return sessionId;
    }
    return createFreshSession();
  };

  const handleNewChat = async () => {
    if (isRunning) {
      return;
    }
    try {
      await createFreshSession();
      setMessages([]);
      setSelectedMessageId("");
      setInspector(null);
      setLiveTurn(null);
      setComposer("");
      setComposerMode("landing");
      setLiveStatus("Fresh session ready.");
      setFocusedArtifactKey(null);
      setHealth({ status: "ready", message: "Backend online" });
    } catch (error) {
      setHealth({
        status: "error",
        message: error instanceof Error ? error.message : "Failed to create a new session.",
      });
    }
  };

  const handleStop = () => {
    abortControllerRef.current?.abort();
  };

  const handleCopyMessage = async (message: ChatMessage) => {
    try {
      await navigator.clipboard.writeText(message.content);
      setLiveStatus("Response copied.");
    } catch {
      setLiveStatus("Could not copy the response.");
    }
  };

  const focusArtifact = (entry: ArtifactEntry) => {
    setSelectedMessageId(entry.messageId);
    setInspector({ messageId: entry.messageId, tab: "artifacts" });
    setInspectorOpen(true);
    setFocusedArtifactKey(entry.key);
    window.requestAnimationFrame(() => {
      document.getElementById(entry.domId)?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  };

  const openInspector = (messageId: string, tab: InspectorTab) => {
    setSelectedMessageId(messageId);
    setInspector({ messageId, tab });
    setInspectorOpen(true);
  };

  const handleSubmit = async () => {
    const question = composer.trim();
    if (!question || isRunning) {
      return;
    }

    const userMessage: ChatMessage = {
      id: createMessageId("user"),
      role: "user",
      content: question,
    };
    setMessages((current) => [...current, userMessage]);
    setComposer("");
    setIsRunning(true);
    setComposerMode("docked-collapsed");
    setLiveStatus("Sending question to the analysts...");
    setLiveTurn({
      question,
      statusMessage: "Sending question to the analysts...",
      events: [],
      artifacts: [],
      startedAt: Date.now(),
    });
    if (allowInlineInspector) {
      setInspectorOpen(true);
    }
    setInspector({ tab: "execution" });

    const pendingEvents: TurnEvent[] = [];
    const pendingArtifacts: Artifact[] = [];
    const abortController = new AbortController();
    abortControllerRef.current = abortController;

    try {
      const currentSessionId = await ensureSession();
      await streamTurn(
        currentSessionId,
        question,
        (envelope: SseEnvelope) => {
          switch (envelope.type) {
            case "turn_started": {
              const payload = envelope.payload as { turn_number?: number };
              setLiveTurn((current) =>
                current
                  ? {
                      ...current,
                      turnNumber: payload.turn_number,
                    }
                  : current,
              );
              if (allowInlineInspector) {
                setInspectorOpen(true);
              }
              setInspector({ tab: "execution" });
              break;
            }
            case "status": {
              const payload = envelope.payload as { message?: string };
              if (payload.message) {
                setLiveStatus(payload.message);
                setLiveTurn((current) =>
                  current
                    ? {
                        ...current,
                        statusMessage: payload.message ?? current.statusMessage,
                      }
                    : current,
                );
              }
              break;
            }
            case "event": {
              const event = envelope.payload as TurnEvent;
              pendingEvents.push(event);
              setLiveTurn((current) =>
                current
                  ? {
                      ...current,
                      events: [...current.events, event],
                    }
                  : current,
              );
              break;
            }
            case "artifact": {
              const artifact = envelope.payload as Artifact;
              pendingArtifacts.push(artifact);
              setLiveTurn((current) =>
                current
                  ? {
                      ...current,
                      artifacts: [...current.artifacts, artifact],
                    }
                  : current,
              );
              break;
            }
            case "turn_completed": {
              const payload = envelope.payload as TurnCompletedPayload;
              const assistantMessage: ChatMessage = {
                id: createMessageId("assistant"),
                role: "assistant",
                content: payload.final_text,
                events: payload.events,
                artifacts: payload.artifacts,
                warnings: payload.warnings,
                durationSeconds: payload.duration_seconds,
              };
              setMessages((current) => [...current, assistantMessage]);
              setSelectedMessageId(assistantMessage.id);
              setInspector({ messageId: assistantMessage.id, tab: "execution" });
              setLiveTurn(null);
              setLiveStatus(`Turn ${payload.turn_number} complete in ${payload.duration_seconds.toFixed(1)}s.`);
              setIsRunning(false);
              setComposerMode("docked-collapsed");
              break;
            }
            case "turn_failed": {
              const payload = envelope.payload as { message: string };
              const assistantMessage: ChatMessage = {
                id: createMessageId("assistant"),
                role: "assistant",
                content: payload.message,
                error: true,
                events: pendingEvents,
                artifacts: pendingArtifacts,
              };
              setMessages((current) => [...current, assistantMessage]);
              setSelectedMessageId(assistantMessage.id);
              setInspector({ messageId: assistantMessage.id, tab: "execution" });
              setLiveTurn(null);
              setLiveStatus("The backend reported a failure.");
              setIsRunning(false);
              setComposerMode("docked-collapsed");
              break;
            }
            default:
              break;
          }
        },
        abortController.signal,
      );
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        const assistantMessage: ChatMessage = {
          id: createMessageId("assistant"),
          role: "assistant",
          content: "Request stopped.",
          error: true,
          events: pendingEvents,
          artifacts: pendingArtifacts,
        };
        setMessages((current) => [...current, assistantMessage]);
        setSelectedMessageId(assistantMessage.id);
        setInspector({ messageId: assistantMessage.id, tab: "execution" });
        setLiveTurn(null);
        setLiveStatus("Request stopped.");
        setIsRunning(false);
        setComposerMode("docked-collapsed");
      } else {
        const assistantMessage: ChatMessage = {
          id: createMessageId("assistant"),
          role: "assistant",
          content: error instanceof Error ? error.message : "Turn failed.",
          error: true,
          events: pendingEvents,
          artifacts: pendingArtifacts,
        };
        setMessages((current) => [...current, assistantMessage]);
        setSelectedMessageId(assistantMessage.id);
        setInspector({ messageId: assistantMessage.id, tab: "execution" });
        setLiveTurn(null);
        setLiveStatus("The request could not be completed.");
        setIsRunning(false);
        setComposerMode("docked-collapsed");
      }
    } finally {
      abortControllerRef.current = null;
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <button className="topbar-brand" onClick={() => void handleNewChat()} type="button" aria-label="Go to home">
          <div className="topbar-title-group">
            <div className="topbar-title">Dexter</div>
          </div>
        </button>
        {hasConversation ? (
          <div className="topbar-actions">
            <Button className="workspace-secondary-button" onClick={() => void handleNewChat()}>
              <MessageSquarePlus className="size-4" />
              <span>New chat</span>
            </Button>
          </div>
        ) : null}
      </header>

      <main
        className={cn(
          "workspace-layout",
          !hasConversation
            ? "workspace-layout-empty"
            : showInlineInspector
              ? "workspace-layout-conversation-with-inspector"
              : "workspace-layout-conversation",
        )}
      >
        <section className="workspace-main">
          {!hasConversation ? (
            <EmptyState
              composer={composer}
              onComposerChange={setComposer}
              onSubmit={() => void handleSubmit()}
              onStop={handleStop}
              isRunning={isRunning}
              onSuggestion={setComposer}
            />
          ) : (
            <>
              <div className="conversation-top-fade" style={showInlineInspector ? { right: "384px" } : undefined} aria-hidden="true" />
              <div className="conversation-bottom-fade" style={showInlineInspector ? { right: "384px" } : undefined} aria-hidden="true" />
              <ConversationView
                messages={messages}
                selectedMessageId={selectedMessageId}
                onOpenInspector={openInspector}
                onCopyMessage={handleCopyMessage}
                liveStatus={liveStatus}
                isRunning={isRunning}
                endRef={conversationEndRef}
                focusedArtifactKey={focusedArtifactKey}
              />
              <div className={cn("composer-dock", showInlineInspector ? "composer-dock-with-inspector" : undefined)}>
                <MessageComposer
                  value={composer}
                  onChange={setComposer}
                  onSubmit={() => void handleSubmit()}
                  onStop={handleStop}
                  disabled={isRunning}
                  isRunning={isRunning}
                  mode={composerMode}
                  onFocus={() => {
                    if (!isRunning) {
                      setComposerMode("docked-expanded");
                    }
                  }}
                />
              </div>
            </>
          )}
        </section>

        {showInlineInspector ? (
          <InspectorPanel
            messages={executionMessages}
            message={inspectorMessage}
            selection={inspector ?? (liveTurn ? { tab: "execution" } : inspectorMessage ? { messageId: inspectorMessage.id, tab: "execution" } : { tab: "data" })}
            onTabChange={(tab) => setInspector((current) => ({ messageId: current?.messageId ?? inspectorMessage?.id, tab }))}
            onClose={() => setInspectorOpen(false)}
            datasets={datasets}
            artifactEntries={artifactEntries}
            onArtifactSelect={focusArtifact}
            liveTurn={liveTurn}
          />
        ) : null}
      </main>

      {hasConversation && allowInlineInspector && !inspectorOpen ? (
        <button
          className="studio-reopen-handle studio-reopen-handle-inline"
          onClick={() => setInspectorOpen(true)}
          type="button"
          aria-label="Open Work Studio"
        >
          <PanelRightOpen className="size-4" />
        </button>
      ) : null}
    </div>
  );
}
