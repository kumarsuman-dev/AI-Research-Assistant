import { FormEvent, useEffect, useState } from 'react';
import {
  ArrowRight,
  FileUp,
  Github,
  Loader2,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { approveTask, createTask, listTasks, uploadDocument } from './api';
import type { TaskResponse } from './types';

type NavSection = 'overview' | 'analysis' | 'findings' | 'references' | 'sources';

export function App() {
  const [tasks, setTasks] = useState<TaskResponse[]>([]);
  const [selectedTask, setSelectedTask] = useState<TaskResponse | null>(null);
  const [query, setQuery] = useState('');
  const [requireHitl, setRequireHitl] = useState(false);
  const [attachedDoc, setAttachedDoc] = useState<string | null>(null);
  const [feedback, setFeedback] = useState('');
  const [activeSection, setActiveSection] = useState<NavSection>('analysis');
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth > 900 : true
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listTasks()
      .then((items) => {
        setTasks(items);
      })
      .catch(() => {
        // Backend may be offline during static preview
      });
  }, []);

  function closeSidebarOnMobile() {
    if (typeof window !== 'undefined' && window.innerWidth <= 900) {
      setSidebarOpen(false);
    }
  }

  function resetToLanding() {
    setSelectedTask(null);
    setQuery('');
    setAttachedDoc(null);
    setError(null);
    setActiveSection('analysis');
    closeSidebarOnMobile();
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const created = await createTask({
        query: query.trim(),
        require_human_approval: requireHitl,
        attached_document: attachedDoc,
      });
      setSelectedTask(created);
      setTasks((prev) => [created, ...prev.filter((t) => t.task_id !== created.task_id)]);
      setActiveSection(created.status === 'awaiting_approval' ? 'overview' : 'analysis');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleFileUpload(file: File | undefined) {
    if (!file) return;
    setError(null);
    try {
      const res = await uploadDocument(file);
      setAttachedDoc(res.filename);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed');
    }
  }

  async function handleApproval(approved: boolean) {
    if (!selectedTask) return;
    setLoading(true);
    setError(null);
    try {
      const updated = await approveTask(selectedTask.task_id, approved, feedback);
      setSelectedTask(updated);
      setTasks((prev) => prev.map((t) => (t.task_id === updated.task_id ? updated : t)));
      setFeedback('');
      setActiveSection('analysis');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval action failed');
    } finally {
      setLoading(false);
    }
  }

  const navItems: { key: NavSection; label: string }[] = [
    { key: 'analysis', label: 'Analysis' },
    { key: 'findings', label: 'Key findings' },
    { key: 'references', label: 'References' },
    { key: 'sources', label: 'Sources' },
  ];

  const isLanding = !selectedTask && !loading;
  const keyFindings = selectedTask?.report?.key_findings ?? [];
  const toolCalls = selectedTask?.tool_calls ?? [];

  return (
    <>
      <header className="topbar">
        <div className="topbar-brand">
          <Sparkles size={15} />
          <span>AI Research &amp; Task Assistant</span>
        </div>
        <div className="topbar-actions" />
      </header>

      <div className="workspace-wrap">
        {sidebarOpen && (
          <div className="mobile-backdrop" onClick={() => setSidebarOpen(false)} />
        )}
        <aside className={`sidebar ${sidebarOpen ? '' : 'collapsed'}`}>
          {!sidebarOpen ? (
            <div className="sidebar-collapsed-top">
              <button
                type="button"
                className="collapse-btn"
                title="Show sidebar"
                aria-label="Show sidebar"
                onClick={() => setSidebarOpen(true)}
              >
                <PanelLeftOpen size={18} />
              </button>
            </div>
          ) : (
            <>
              <div className="sidebar-header">
                <div className="brand-row">
                  <Sparkles size={16} color="#1d4ed8" />
                  <span>Research Assistant</span>
                  <span className="beta-badge">BETA</span>
                </div>
                <button
                  type="button"
                  className="collapse-btn"
                  title="Hide sidebar"
                  aria-label="Hide sidebar"
                  onClick={() => setSidebarOpen(false)}
                >
                  <PanelLeftClose size={17} />
                </button>
              </div>

              <button type="button" className="new-topic-btn" onClick={resetToLanding}>
                <Plus size={14} /> Start a new topic
              </button>

              {selectedTask && (
                <>
                  <button
                    type="button"
                    className="plan-pill-btn"
                    onClick={() => {
                      setActiveSection('overview');
                      closeSidebarOnMobile();
                    }}
                  >
                    Research Plan
                  </button>

                  <nav className="nav-steps" aria-label="Research sections">
                    {navItems.map((item) => (
                      <button
                        key={item.key}
                        type="button"
                        className={`nav-step-btn ${activeSection === item.key ? 'active' : ''}`}
                        onClick={() => {
                          setActiveSection(item.key);
                          closeSidebarOnMobile();
                        }}
                      >
                        <span className="step-dot" />
                        <span>{item.label}</span>
                      </button>
                    ))}
                  </nav>
                </>
              )}

              <div className="sidebar-divider" />

              <span className="history-header">Recent Tasks ({tasks.length})</span>
              <div className="task-list">
                {tasks.length === 0 ? (
                  <div style={{ fontSize: '0.8rem', color: 'var(--muted-light)' }}>
                    No saved research tasks yet.
                  </div>
                ) : (
                  tasks.map((task) => (
                    <button
                      key={task.task_id}
                      type="button"
                      className={`task-item ${selectedTask?.task_id === task.task_id ? 'active' : ''}`}
                      onClick={() => {
                        setSelectedTask(task);
                        setQuery(task.query);
                        setActiveSection('analysis');
                        closeSidebarOnMobile();
                      }}
                    >
                      <div className="task-item-title">{task.query}</div>
                      <span className={`badge ${task.status}`}>{task.status.replace('_', ' ')}</span>
                    </button>
                  ))
                )}
              </div>
            </>
          )}
        </aside>

        <main className={`main-card ${isLanding ? 'landing' : 'active-view'}`}>
          <section className="search-stage">
            {isLanding && (
              <div className="hero-header">
                <div className="hero-title-row">
                  <Sparkles size={22} color="#1d4ed8" />
                  <h1 className="hero-title">Research Assistant</h1>
                  <span className="beta-badge">BETA</span>
                </div>
                <p className="hero-subtitle">
                  Ask a research question or task and explore source-backed findings.
                </p>
              </div>
            )}

            <form className="pill-search-form" onSubmit={handleSubmit}>
              <div className="pill-input-wrap">
                <input
                  type="text"
                  className="pill-input"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Ask your research question..."
                />
                <button
                  type="submit"
                  className="pill-submit-btn"
                  disabled={loading || !query.trim()}
                  title="Run Research"
                >
                  {loading ? (
                    <Loader2 size={17} style={{ animation: 'spin 1s linear infinite' }} />
                  ) : (
                    <ArrowRight size={17} />
                  )}
                </button>
              </div>

              <div className="pill-options">
                <label className="option-label">
                  <input
                    type="checkbox"
                    checked={requireHitl}
                    onChange={(e) => setRequireHitl(e.target.checked)}
                  />
                  Require Human Approval (HITL)
                </label>

                <label className="option-label">
                  <FileUp size={14} />
                  <span>{attachedDoc ? `Attached: ${attachedDoc}` : 'Attach Doc'}</span>
                  <input
                    type="file"
                    accept=".txt,.md,.json,.csv,.pdf"
                    style={{ display: 'none' }}
                    onChange={(e) => handleFileUpload(e.target.files?.[0])}
                  />
                </label>
              </div>
            </form>

            {error && (
              <div style={{ color: 'var(--red)', fontSize: '0.88rem', fontWeight: 500 }}>
                {error}
              </div>
            )}
          </section>

          {!isLanding && (
            <div className="results-container">
              {selectedTask?.status === 'awaiting_approval' && (
                <section className="hitl-banner">
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 8,
                      fontWeight: 700,
                      color: 'var(--amber)',
                    }}
                  >
                    <ShieldAlert size={18} />
                    Human-in-the-Loop Approval Required
                  </div>
                  <div style={{ fontSize: '0.9rem' }}>
                    {selectedTask.plan?.approval_reason ||
                      'Review the research plan and collected tool outputs before generating the final report.'}
                  </div>
                  <input
                    type="text"
                    className="hitl-input"
                    value={feedback}
                    onChange={(e) => setFeedback(e.target.value)}
                    placeholder="Optional reviewer feedback..."
                  />
                  <div className="hitl-actions">
                    <button
                      className="btn-approve"
                      type="button"
                      disabled={loading}
                      onClick={() => handleApproval(true)}
                    >
                      Approve &amp; Generate Report
                    </button>
                    <button
                      className="btn-reject"
                      type="button"
                      disabled={loading}
                      onClick={() => handleApproval(false)}
                    >
                      Reject Task
                    </button>
                  </div>
                </section>
              )}

              <section className="two-col-grid">
                <div className="panel-card">
                  <h3>Key findings</h3>
                  {loading ? (
                    <div>
                      <div className="finding-row">
                        <span className="finding-dot" />
                        <div className="skeleton-line" style={{ width: '92%' }} />
                      </div>
                      <div className="finding-row">
                        <span className="finding-dot" />
                        <div className="skeleton-line" style={{ width: '78%' }} />
                      </div>
                      <div className="finding-row">
                        <span className="finding-dot" />
                        <div className="skeleton-line" style={{ width: '85%' }} />
                      </div>
                    </div>
                  ) : keyFindings.length > 0 ? (
                    keyFindings.slice(0, 5).map((item, idx) => (
                      <div key={idx} className="finding-row">
                        <span className="finding-dot" />
                        <span>{item}</span>
                      </div>
                    ))
                  ) : (
                    <div style={{ color: 'var(--muted-light)', fontSize: '0.88rem' }}>
                      No key findings generated yet.
                    </div>
                  )}
                </div>

                <div className="panel-card">
                  <h3>Sources &amp; references</h3>
                  <div className="source-pill-list">
                    {loading ? (
                      <>
                        <div className="source-pill">
                          <span>Running LangGraph tools...</span>
                          <span className="source-pill-meta">in progress</span>
                        </div>
                      </>
                    ) : (
                      toolCalls.map((tc, idx) => (
                        <div key={idx} className="source-pill">
                          <span>{tc.tool_name.replace('_', ' ')}</span>
                          <span className="source-pill-meta">
                            {tc.used_fallback ? 'fallback' : tc.success ? `${tc.duration_ms} ms` : 'failed'}
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </section>

              {selectedTask && !loading && (
                <section className="panel-card">
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      marginBottom: 14,
                    }}
                  >
                    <h3 style={{ margin: 0 }}>
                      {activeSection === 'overview' && 'Research Plan & Execution Steps'}
                      {activeSection === 'analysis' && (selectedTask.report?.title || 'Detailed Analysis')}
                      {activeSection === 'findings' && 'Executive Summary & Metrics'}
                      {activeSection === 'references' &&
                        `LangGraph Execution Trace (${selectedTask.execution_trace.length})`}
                      {activeSection === 'sources' && `Tool Executions (${selectedTask.tool_calls.length})`}
                    </h3>
                    <span className={`badge ${selectedTask.status}`}>
                      {selectedTask.status.replace('_', ' ')}
                    </span>
                  </div>

                  {activeSection === 'overview' && selectedTask.plan && (
                    <div>
                      {selectedTask.plan.steps.map((step) => (
                        <div key={step.step_id} className="trace-row">
                          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                            <strong>
                              Step {step.step_id}: {step.title}
                            </strong>
                            <span className="mono" style={{ color: 'var(--blue)' }}>
                              {step.recommended_tool || 'auto'} · {step.status}
                            </span>
                          </div>
                          <div style={{ fontSize: '0.88rem', color: 'var(--muted)' }}>
                            {step.description}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {activeSection === 'analysis' && (
                    <div>
                      {selectedTask.report ? (
                        <>
                          <pre className="analysis-pre">{selectedTask.report.detailed_analysis}</pre>
                          {selectedTask.report.calculations_or_metrics.length > 0 && (
                            <div style={{ marginTop: 14 }}>
                              <strong>Calculations &amp; Metrics</strong>
                              <ul>
                                {selectedTask.report.calculations_or_metrics.map((m, i) => (
                                  <li key={i} style={{ marginTop: 4 }}>
                                    {m}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </>
                      ) : (
                        <pre className="analysis-pre">
                          {selectedTask.final_markdown || 'Analysis is not ready yet.'}
                        </pre>
                      )}
                    </div>
                  )}

                  {activeSection === 'findings' && (
                    <div>
                      {selectedTask.report ? (
                        <>
                          <p style={{ marginTop: 0, lineHeight: 1.6 }}>
                            {selectedTask.report.executive_summary}
                          </p>
                          {selectedTask.report.calculations_or_metrics.length > 0 && (
                            <div style={{ marginTop: 12 }}>
                              <strong>Calculations &amp; Metrics:</strong>
                              <ul>
                                {selectedTask.report.calculations_or_metrics.map((m, i) => (
                                  <li key={i}>{m}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                          <div style={{ fontSize: '0.84rem', color: 'var(--muted-light)', marginTop: 10 }}>
                            Confidence Score: {(selectedTask.report.confidence_score * 100).toFixed(0)}% · Task ID:{' '}
                            <span className="mono">{selectedTask.task_id}</span>
                          </div>
                        </>
                      ) : (
                        <div style={{ color: 'var(--muted)' }}>
                          {selectedTask.final_markdown || 'Waiting for task completion.'}
                        </div>
                      )}
                    </div>
                  )}

                  {activeSection === 'references' && (
                    <div>
                      {selectedTask.execution_trace.map((ev, i) => (
                        <div key={i} className="trace-row">
                          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                            <strong className="mono" style={{ color: 'var(--blue)' }}>
                              {ev.node}
                            </strong>
                            <span className="mono" style={{ color: 'var(--muted-light)' }}>
                              {ev.status}
                            </span>
                          </div>
                          <div style={{ fontSize: '0.88rem' }}>{ev.message}</div>
                        </div>
                      ))}
                    </div>
                  )}

                  {activeSection === 'sources' && (
                    <div>
                      {selectedTask.tool_calls.map((tc, i) => (
                        <div key={i} className="trace-row">
                          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                            <strong className="mono" style={{ color: tc.success ? 'var(--green)' : 'var(--red)' }}>
                              {tc.tool_name} (step {tc.step_id}, attempt {tc.attempt})
                            </strong>
                            <span className="mono" style={{ color: 'var(--muted-light)' }}>
                              {tc.duration_ms} ms
                            </span>
                          </div>
                          <pre className="analysis-pre" style={{ margin: 0 }}>
                            {tc.output || tc.error || 'No output'}
                          </pre>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              )}
            </div>
          )}
        </main>
      </div>

      <footer className="footerbar">
        <div className="footer-note">
          AI-generated research can make mistakes — verify critical facts &amp; calculations. Powered by LangGraph, FastAPI &amp; Gemini/OpenAI.
        </div>
        <div className="footer-links">
          <span>© {new Date().getFullYear()} Suman Kumar</span>
          <a
            href="https://github.com/kumarsuman-dev"
            target="_blank"
            rel="noopener noreferrer"
            className="footer-github-link"
          >
            <Github size={14} />
            <span>github.com/kumarsuman-dev</span>
          </a>
          <a
            href="https://github.com/kumarsuman-dev/AI-Research-Assistant"
            target="_blank"
            rel="noopener noreferrer"
            className="footer-github-link"
          >
            <span>Source Code</span>
          </a>
        </div>
      </footer>
    </>
  );
}

export default App;
