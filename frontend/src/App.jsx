import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useEffect, useMemo, useState } from 'react'
import {
  Activity, ArrowUpRight, BookOpen, Boxes, Braces,
  CheckCircle2, ChevronRight, Clock3, Code2, Command,
  Database, FileCode2, FileText, FolderGit2, GitBranch,
  GitCommitHorizontal, LayoutDashboard, MessageSquare,
  Network, RefreshCw, Search, Send, ShieldCheck, Sparkles,
  Terminal, X, Zap,
} from 'lucide-react'
import './App.css'
import RelationshipGraph from './RelationshipGraph'
const PROJECT_ID = '' // first available project is selected automatically
const NAVIGATION = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'commits', label: 'Commit history', icon: GitCommitHorizontal },
  { id: 'memory', label: 'Engineering memory', icon: MessageSquare },
  { id: 'files', label: 'Repository explorer', icon: FolderGit2 },
  { id: 'symbols', label: 'Code symbols', icon: Braces },
  { id: 'relationships', label: 'Code relationships', icon: Network },
  { id: 'dependencies', label: 'Dependencies', icon: Boxes },
]
const ENDPOINTS = {
  files: 'files',
  symbols: 'symbols',
  relationships: 'relationships',
  dependencies: 'dependencies',
  commits: 'commits',
}
const number = (value) => Number(value || 0).toLocaleString()
function IconButton({ children, onClick, title }) {
  return (
    <button className="icon-button" onClick={onClick} title={title}>
      {children}
    </button>
  )
}
function StatCard({ label, value, detail, icon: Icon, accent }) {
  return (
    <div className="stat-card">
      <div className={`stat-icon ${accent}`}><Icon size={19} /></div>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{number(value)}</div>
      <div className="stat-detail">{detail}</div>
    </div>
  )
}
function Badge({ children, tone = 'default' }) {
  return <span className={`badge badge-${tone}`}>{children}</span>
}
function EmptyState({ message }) {
  return (
    <div className="empty-state">
      <Database size={24} />
      <p>{message}</p>
    </div>
  )
}
export default function App() {
  const [projects, setProjects] = useState([])
  const [activeProjectId, setActiveProjectId] = useState(PROJECT_ID)
  const [githubUrl, setGithubUrl] = useState('')
  const [importing, setImporting] = useState(false)
  const [importMessage, setImportMessage] = useState(null)
  const [project, setProject] = useState(null)
  const [active, setActive] = useState('overview')
  const [records, setRecords] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [selectedFile, setSelectedFile] = useState(null)
  const [question, setQuestion] = useState('')
  const [insight, setInsight] = useState(null)
  const [insightBusy, setInsightBusy] = useState(false)
  const [commitExplain, setCommitExplain] = useState(null)
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      content: 'I can analyze the selected repository using repository search and the configured AI provider. Ask about its architecture, code, dependencies, or relationships.',
      sources: [],
    },
  ])
  async function fetchJSON(url) {
    const response = await fetch(url)
    if (!response.ok) {
      throw new Error(`API request failed (${response.status}): ${url}`)
    }
    return response.json()
  }
  async function loadProject(preferredId = activeProjectId) {
    setLoading(true)
    setError('')
    setInsight(null)
    setCommitExplain(null)
    try {
      const data = await fetchJSON('/api/projects')
      const items = data.projects || []
      setProjects(items)
      const current = items.find((item) => item.id === preferredId) || items.find((item) => item.id === PROJECT_ID) || items[0]
      if (!current) {
        setProject(null)
        setRecords({})
        return
      }
      setProject(current)
      const [detail, files, symbols, relationships, dependencies, commits] =
        await Promise.all([
          fetchJSON(`/api/projects/${current.id}`),
          fetchJSON(`/api/projects/${current.id}/files`),
          fetchJSON(`/api/projects/${current.id}/symbols`),
          fetchJSON(`/api/projects/${current.id}/relationships`),
          fetchJSON(`/api/projects/${current.id}/dependencies`),
          fetchJSON(`/api/projects/${current.id}/commits`),
        ])
      setProject(detail.project || current)
      setRecords({
        files: files.files || [],
        symbols: symbols.symbols || [],
        relationships: relationships.relationships || [],
        dependencies: dependencies.dependencies || [],
        commits: commits.commits || [],
      })
    } catch (err) {
      setError(err.message || 'Unable to connect to the VTrace API.')
    } finally {
      setLoading(false)
    }
  }
  async function importRepository(event) {
    event.preventDefault()
    if (!githubUrl.trim() || importing) return
    setImporting(true)
    setImportMessage(null)
    setError('')
    try {
      const response = await fetch('/api/repositories/clone', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: githubUrl.trim() }),
      })
      const data = await response.json()
      if (!response.ok) {
        throw new Error(data.detail || data.message || 'Repository import failed.')
      }
      const imported = data.repository
      setGithubUrl('')
      setActiveProjectId(imported.id)
      setImportMessage({
        type: 'success',
        text: `${imported.name} imported successfully. ${imported.file_count ?? 0} files and ${imported.commit_count ?? 0} commits indexed.`,
      })
      setActive('overview')
      setSearch('')
      await loadProject(imported.id)
    } catch (err) {
      setImportMessage({
        type: 'error',
        text: err.message || 'Unable to import repository. Check that the backend is running.',
      })
    } finally {
      setImporting(false)
    }
  }
  useEffect(() => {
    loadProject()
  }, [])
  const currentRecords = records[active] || []
  const filteredRecords = useMemo(() => {
    const query = search.trim().toLowerCase()
    if (!query) return currentRecords
    return currentRecords.filter((record) =>
      Object.values(record).some((value) =>
        String(value ?? '').toLowerCase().includes(query)
      )
    )
  }, [currentRecords, search])
  const fileMap = useMemo(
    () => Object.fromEntries((records.files || []).map((file) => [file.path, file])),
    [records.files]
  )
  async function loadOverview(refresh = false) {
    if (!project?.id) return
    setInsightBusy(true)
    try {
      setInsight(await fetchJSON(`/api/projects/${project.id}/insights/overview${refresh ? '?refresh=true' : ''}`))
    } catch (err) {
      setInsight({ overview: `Could not generate the overview: ${err.message}`, mode: 'error' })
    } finally {
      setInsightBusy(false)
    }
  }
  async function explainCommit(hash) {
    if (!project?.id || !hash) return
    setCommitExplain({ hash, text: 'Analyzing this change…' })
    try {
      const response = await fetch(`/api/projects/${project.id}/commits/${hash}/explain`, { method: 'POST' })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Explanation failed.')
      setCommitExplain({ hash, text: data.explanation, note: data.llm_error })
    } catch (err) {
      setCommitExplain({ hash, text: `Could not explain this commit: ${err.message}` })
    }
  }
  async function answerQuestion(rawQuestion) {
    const q = rawQuestion.trim()
    if (!q) return
    setMessages((previous) => [
      ...previous,
      { role: 'user', content: q, sources: [] },
      { role: 'assistant', content: 'Searching indexed repository evidence...', sources: [], pending: true },
    ])
    setQuestion('')
    try {
      if (!project?.id) throw new Error('Select a repository first.')
      const response = await fetch(`/api/projects/${project.id}/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: q, limit: 5 }),
      })
      const data = await response.json()
      if (!response.ok) {
        throw new Error(data.detail || 'Repository retrieval failed.')
      }
      setMessages((previous) => {
        const updated = [...previous]
        const last = updated.length - 1
        if (updated[last]?.pending) {
          updated[last] = {
            role: 'assistant',
            content: data.answer || 'No answer was returned.',
            sources: (data.sources || []).map((source) => source.path),
          }
        }
        return updated
      })
    } catch (err) {
      setMessages((previous) => {
        const updated = [...previous]
        const last = updated.length - 1
        if (updated[last]?.pending) {
          updated[last] = {
            role: 'assistant',
            content: `Unable to retrieve repository evidence: ${err.message}`,
            sources: [],
          }
        }
        return updated
      })
    }
  }
  const titles = {
    overview: ['Project overview', 'A live view of your indexed codebase.'],
    files: ['Repository explorer', 'Browse indexed files and their content previews.'],
    symbols: ['Code symbols', 'Inspect extracted classes, functions, and methods.'],
    relationships: ['Code relationships', 'Explore recorded imports, calls, and dependencies between code elements.'],
    dependencies: ['Dependencies', 'Review dependencies extracted from the repository.'],
    commits: ['Commit history', 'Review the indexed version-control history.'],
    memory: ['Engineering memory', 'Ask questions grounded in the existing repository index.'],
  }
  function renderTable() {
    const config = {
      files: [
        ['path', 'File path'],
        ['language', 'Language'],
        ['file_type', 'Type'],
        ['line_count', 'Lines'],
      ],
      symbols: [
        ['name', 'Symbol'],
        ['kind', 'Kind'],
        ['line_start', 'Start line'],
        ['docstring', 'Description'],
      ],
      relationships: [
        ['source_id', 'Source'],
        ['relation_type', 'Relationship'],
        ['target_id', 'Target'],
      ],
      dependencies: [
        ['name', 'Package'],
        ['version', 'Version'],
        ['ecosystem', 'Ecosystem'],
        ['source_file', 'Source file'],
      ],
      commits: [
        ['message', 'Commit message'],
        ['author_name', 'Author'],
        ['commit_hash', 'Hash'],
        ['timestamp', 'Timestamp'],
      ],
    }[active] || []
    if (!filteredRecords.length) {
      return <EmptyState message={search ? 'No records match your search.' : 'No indexed records available.'} />
    }
    return (
      <div className="table-scroll">
        <table>
          <thead>
            <tr>{config.map(([key, label]) => <th key={key}>{label}</th>)}{active === 'commits' && <th>Why?</th>}</tr>
          </thead>
          <tbody>
            {filteredRecords.map((record, index) => (
              <tr key={record.id || index} onClick={() => active === 'files' && setSelectedFile(record)}>
                {config.map(([key]) => (
                  <td key={key}>
                    {key === 'relation_type' ? (
                      <Badge tone="blue">{record[key]}</Badge>
                    ) : key === 'kind' ? (
                      <Badge>{record[key]}</Badge>
                    ) : (
                      <span className={key === 'path' || key === 'name' ? 'mono primary-cell' : ''}>
                        {String(record[key] ?? '—').slice(0, key === 'docstring' ? 100 : 180)}
                      </span>
                    )}
                  </td>
                ))}
                {active === 'commits' && (
                  <td><button className="text-action" onClick={(event) => { event.stopPropagation(); explainCommit(record.commit_hash) }}>Explain <Sparkles size={13} /></button></td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Command size={21} /></div>
          <div>
            <div className="brand-name">VTrace<span>.</span></div>
            <div className="brand-subtitle">ENGINEERING INTELLIGENCE</div>
          </div>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <div className="workspace-switch">
          <div className="workspace-avatar">A</div>
          <div className="workspace-info">
            <strong>{project?.name || 'Loading project'}</strong>
            <select
              aria-label="Switch repository"
              value={project?.id || ''}
              onChange={(event) => {
                setActiveProjectId(event.target.value)
                loadProject(event.target.value)
              }}
              disabled={!projects.length || loading}
            >
              {projects.map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </div>
          <ChevronRight size={15} />
        </div>
        <div className="nav-label">PLATFORM</div>
        <nav className="nav-list">
          {NAVIGATION.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={`nav-item ${active === id ? 'active' : ''}`}
              onClick={() => { setActive(id); setSearch(''); setSelectedFile(null) }}
            >
              <Icon size={17} strokeWidth={1.8} />
              <span>{label}</span>
              {id === 'memory' && <span className="nav-indicator" />}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="local-card">
            <div className="local-card-icon"><ShieldCheck size={17} /></div>
            <div>
              <strong>Local-first workspace</strong>
              <p>Repository data served by your local API.</p>
            </div>
          </div>
          <div className="user-row">
            <div className="user-avatar">VT</div>
            <div className="user-meta"><strong>Developer</strong><span>Personal workspace</span></div>
            <Zap size={16} className="muted-icon" />
          </div>
        </div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>Workspace</span><ChevronRight size={14} />
            <strong>{titles[active][0]}</strong>
          </div>
          <div className="topbar-actions">
            <div className="connection"><span className={`connection-dot ${error ? 'offline' : ''}`} />{error ? 'API disconnected' : 'Local API'}</div>
            <IconButton title="Refresh repository data" onClick={loadProject}><RefreshCw size={16} /></IconButton>
          </div>
        </header>
        <div className="page-content">
          {error && (
            <div className="error-banner">
              <Activity size={17} />
              <div><strong>Cannot load repository data</strong><p>{error} Start the FastAPI backend on port 8000 and refresh.</p></div>
              <button onClick={loadProject}><RefreshCw size={15} /> Retry</button>
            </div>
          )}
          <section className="import-panel">
            <div>
              <h3>Connect a GitHub repository</h3>
              <p>Import a public repository into your local VTrace workspace.</p>
            </div>
            <form className="import-form" onSubmit={importRepository}>
              <input
                type="url"
                value={githubUrl}
                onChange={(event) => setGithubUrl(event.target.value)}
                placeholder="https\://github.com/owner/repository"
                aria-label="GitHub repository URL"
                required
              />
              <button type="submit" disabled={importing || !githubUrl.trim()}>
                {importing ? <><RefreshCw size={15} className="spin" /> Importing…</> : <><FolderGit2 size={15} /> Import repository</>}
              </button>
            </form>
            {importMessage && (
              <div className={`import-message ${importMessage.type}`} role="status">
                {importMessage.text}
              </div>
            )}
          </section>
          <section className="page-heading">
            <div>
              <div className="eyebrow"><span className="eyebrow-dot" /> CODEBASE INTELLIGENCE</div>
              <h1>{titles[active][0]}</h1>
              <p>{titles[active][1]}</p>
            </div>
            <button className="refresh-button" onClick={loadProject}><RefreshCw size={15} /> Refresh data</button>
          </section>
          {loading ? (
            <div className="loading-state"><RefreshCw size={20} className="spin" /> Loading indexed repository data…</div>
          ) : !project ? (
            <EmptyState message="No project has been indexed yet." />
          ) : active === 'overview' ? (
            <>
              <section className="project-banner">
                <div className="project-symbol"><Code2 size={25} /></div>
                <div className="project-info">
                  <div className="project-name-row">
                    <h2>{project?.name || 'Loading repository...'}</h2>
                    <Badge tone="green">{project.status || 'Available'}</Badge>
                  </div>
                  <p>{project.path}</p>
                  <div className="project-meta">
                    <span><FolderGit2 size={14} /> Local repository</span>
                    <span><Clock3 size={14} /> Last indexed {project.last_analyzed_at ? new Date(project.last_analyzed_at.replace(' ', 'T')).toLocaleString() : '—'}</span>
                  </div>
                </div>
                <div className="project-progress">
                  <div className="progress-label"><span>Analysis progress</span><strong>{project.progress ?? 0}%</strong></div>
                  <div className="progress-track"><div style={{ width: `${Math.max(0, Math.min(100, project.progress || 0))}%` }} /></div>
                  <span className="progress-caption">{project.current_step || 'Awaiting analysis'}</span>
                </div>
              </section>
              <section className="stats-grid">
                <StatCard label="Indexed files" value={project.file_count} detail="Repository inventory" icon={FileCode2} accent="purple" />
                <StatCard label="Code symbols" value={records.symbols?.length} detail="Classes, methods & functions" icon={Braces} accent="blue" />
                <StatCard label="Commits" value={project.commit_count} detail="Version history indexed" icon={GitBranch} accent="green" />
                <StatCard label="Dependencies" value={project.dependency_count} detail="Extracted package records" icon={Boxes} accent="orange" />
              </section>
              <section className="panel recent-panel">
                <div className="panel-heading">
                  <div><h3>Recent commits</h3><p>Available entries from the local commit index</p></div>
                  <button className="text-action" onClick={() => setActive('commits')}>Commit history <ArrowUpRight size={14} /></button>
                </div>
                {(records.commits || []).slice(0, 4).map((commit, index) => (
                  <div className="commit-row" key={commit.id || index}>
                    <div className="commit-rail"><span /></div>
                    <div className="commit-body"><strong>{commit.message || 'Commit message unavailable'}</strong><span>{commit.author_name || 'Unknown author'} · {commit.timestamp || 'Date unavailable'}</span></div>
                    <code>{String(commit.commit_hash || '').slice(0, 8) || '—'}</code>
                  </div>
                ))}
                {!records.commits?.length && <EmptyState message="No commit records available." />}
              </section>
             <section className="panel memory-feature-panel">
               <div className="panel-heading">
                 <div>
                   <h3>Engineering memory</h3>
                   <p>Explore repository evidence and ask questions about architecture, implementation, and project history.</p>
                 </div>
                 <button className="text-action" onClick={() => setActive('memory')}>
                   Open engineering memory <ArrowUpRight size={14} />
                 </button>
               </div>
               <div className="architecture-note">
                 <div className="note-icon"><MessageSquare size={17} /></div>
                 <div>
                   <strong>Understand the reasoning behind the code</strong>
                   <p>Use indexed repository context to investigate how components work together and summarize the commit history. Answers depend on the available indexed evidence.</p>
                 </div>
               </div>
             </section>
             <section className="overview-grid">
                <div className="panel">
                  <div className="panel-heading">
                    <div><h3>Repository files</h3><p>Files discovered during indexing</p></div>
                    <button className="text-action" onClick={() => setActive('files')}>View all <ArrowUpRight size={14} /></button>
                  </div>
                  <div className="file-list">
                    {(records.files || []).slice(0, 6).map((file) => (
                      <button className="file-row" key={file.id} onClick={() => { setSelectedFile(file); setActive('files') }}>
                        <div className={`file-type-icon ${file.language === 'Python' ? 'python' : 'document'}`}>
                          {file.language === 'Python' ? <FileCode2 size={16} /> : <FileText size={16} />}
                        </div>
                        <div className="file-row-info"><strong>{file.path}</strong><span>{file.language} · {file.line_count ?? 0} lines</span></div>
                        <ChevronRight size={15} className="muted-icon" />
                      </button>
                    ))}
                    {!records.files?.length && <EmptyState message="No files indexed." />}
                  </div>
                </div>
                <div className="panel">
                  <div className="panel-heading">
                    <div><h3>Architecture snapshot</h3><p>Language distribution from indexed metadata</p></div>
                    <BookOpen size={17} className="muted-icon" />
                  </div>
                  <div className="language-chart">
                    {Object.entries(
                      typeof project.language_stats === 'string'
                        ? JSON.parse(project.language_stats || '{}')
                        : project.language_stats || {}
                    ).sort((a, b) => b[1] - a[1]).map(([language, count], index, list) => {
                      const total = list.reduce((sum, item) => sum + Number(item[1] || 0), 0) || 1
                      return (
                        <div className="language-row" key={language}>
                          <div className="language-label"><span>{language}</span><strong>{count} files</strong></div>
                          <div className="language-track"><div className={`language-fill fill-${index % 4}`} style={{ width: `${Number(count) / total * 100}%` }} /></div>
                        </div>
                      )
                    })}
                  </div>
                  <div className="architecture-note">
                    <div className="note-icon"><Sparkles size={17} /></div>
                    <div><strong>Indexed repository context</strong><p>Browse symbols and relationships to trace how modules interact.</p></div>
                  </div>
                </div>
              </section>
              <section className="panel">
                <div className="panel-heading">
                  <div><h3>AI repository overview</h3><p>What this project does, how it is organised, and how it has evolved</p></div>
                  <button className="text-action" disabled={insightBusy} onClick={() => loadOverview(Boolean(insight))}>{insightBusy ? 'Analyzing…' : insight ? 'Regenerate' : 'Generate overview'} <Sparkles size={14} /></button>
                </div>
                {insight ? (
                  <>
                    <div className="preview-meta">{insight.mode === 'ai' ? `Written by ${insight.model}` : 'Basic summary (no AI model connected)'}{insight.llm_error ? ` · ${insight.llm_error}` : ''}</div>
                    <pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', lineHeight: 1.6, margin: 0, padding: '4px 20px 20px' }}>{insight.overview}</pre>
                  </>
                ) : (
                  <EmptyState message="Click “Generate overview” and VTrace will explain this repository." />
                )}
              </section>
            </>
          ) : active === 'memory' ? (
            <section className="chat-layout">
              <div className="chat-main panel">
                <div className="chat-heading">
                  <div className="chat-avatar"><Sparkles size={20} /></div>
                  <div><h3>Repository assistant</h3><p><span className="connection-dot" /> Local RAG enabled</p></div>
                  <Badge tone="blue">Repository AI assistant</Badge>
                </div>
                <div className="messages">
                  {messages.map((message, index) => (
                    <div className={`message message-${message.role}`} key={index}>
                      {message.role === 'assistant' && <div className="message-avatar"><Command size={15} /></div>}
                      <div className="message-content">
                        <div className="message-role">{message.role === 'assistant' ? 'VTrace' : 'You'}</div>
                       
                       <div className="message-text">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>
                         {message.content}
                        </ReactMarkdown>
                       </div>

                        {!!message.sources?.length && (
                          <div className="source-chips"><span>Sources</span>{message.sources.map((source) => <code key={source}>{source}</code>)}</div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
                <form className="chat-input" onSubmit={(event) => { event.preventDefault(); answerQuestion(question) }}>
                  <input value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about this repository's architecture…" />
                  <button type="submit" disabled={!question.trim()}><Send size={16} /> Ask</button>
                </form>
                <div className="chat-footnote"><ShieldCheck size={13} /> Answers use retrieved repository context and the configured AI provider.</div>
              </div>
              <aside className="chat-aside panel">
                <h3>Suggested questions</h3>
                <p>Explore the indexed codebase.</p>
                {[
                  'Explain the authentication flow',
                  'Which dependencies are used?',
                  'Show the code relationships',
                  'What classes and methods are indexed?',
                  'Summarize the commit history',
                ].map((item) => (
                  <button key={item} className="suggestion" onClick={() => answerQuestion(item)}>
                    <MessageSquare size={15} /><span>{item}</span><ArrowUpRight size={14} />
                  </button>
                ))}
                <div className="evidence-card"><Database size={16} /><div><strong>Evidence available</strong><p>{records.files?.length || 0} files · {records.symbols?.length || 0} symbols · {records.relationships?.length || 0} relationships</p></div></div>
              </aside>
            </section>
          ) : (
            <>
              <section className="panel data-panel">
                <div className="panel-heading data-heading">
                  <div><h3>{titles[active][0]}</h3><p>{filteredRecords.length} records{search ? ' matching your search' : ' in the local index'}</p></div>
                  <div className="search-box"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder={`Search ${active}…`} /><kbd>⌘ F</kbd>{search && <IconButton title="Clear search" onClick={() => setSearch('')}><X size={14} /></IconButton>}</div>
                </div>
                {selectedFile && active === 'files' && (
                  <div className="file-preview">
                    <div className="preview-header"><div><FileCode2 size={16} /><strong>{selectedFile.path}</strong></div><IconButton title="Close preview" onClick={() => setSelectedFile(null)}><X size={15} /></IconButton></div>
                    <div className="preview-meta">{selectedFile.language} · {selectedFile.line_count} lines · {selectedFile.size_bytes} bytes</div>
                    <pre>{selectedFile.content_preview || 'No content preview was stored during indexing.'}</pre>
                    <div className="preview-footnote">Preview only. This is not the complete source file.</div>
                  </div>
                )}
                {active === 'commits' && commitExplain && (
                  <div className="file-preview">
                    <div className="preview-header"><div><GitCommitHorizontal size={16} /><strong>Why this change · {String(commitExplain.hash).slice(0, 8)}</strong></div><IconButton title="Close" onClick={() => setCommitExplain(null)}><X size={15} /></IconButton></div>
                    {commitExplain.note && <div className="preview-meta">{commitExplain.note}</div>}
                    <pre style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit', lineHeight: 1.6 }}>{commitExplain.text}</pre>
                  </div>
                )}
                {active === 'relationships' && (
                  <RelationshipGraph relationships={filteredRecords} />
                )}
                {renderTable()}
              </section>
            </>
          )}
          <footer className="page-footer">
            <span><span className="connection-dot" /> VTrace local workspace</span>
            <span>Repository data · {project?.name || 'Loading repository...'}</span>
          </footer>
        </div>
      </main>
    </div>
  )
}
