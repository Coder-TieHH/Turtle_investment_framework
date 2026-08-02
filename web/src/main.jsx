import React, { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

const api = async (path, options = {}) => {
  const response = await fetch(`/api${path}`, { headers: { 'Content-Type': 'application/json', ...(options.headers || {}) }, ...options })
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || `请求失败 (${response.status})`)
  return response.status === 202 || response.status === 204 ? null : response.json()
}

function NewAnalysis({ onCreated }) {
  const [stockCode, setStockCode] = useState('')
  const [channel, setChannel] = useState('')
  const [prompt, setPrompt] = useState('')
  const [error, setError] = useState('')
  const submit = async (event) => {
    event.preventDefault(); setError('')
    try { onCreated(await api('/analyses', { method: 'POST', body: JSON.stringify({ stock_code: stockCode, holding_channel: channel || null, prompt: prompt || null }) })) }
    catch (err) { setError(err.message) }
  }
  return <form className="new-analysis" onSubmit={submit}>
    <label>股票代码<input required placeholder="600887 / 00700.HK / AAPL" value={stockCode} onChange={e => setStockCode(e.target.value)} /></label>
    <label>持有渠道（可选）<input placeholder="A股账户 / 港股通 / 美股券商" value={channel} onChange={e => setChannel(e.target.value)} /></label>
    <label>Agent 任务说明（可选）<textarea placeholder="例如：按龟龟策略分析并重点核查应收账款和资本开支。" value={prompt} onChange={e => setPrompt(e.target.value)} /></label>
    {error && <p className="error">{error}</p>}<button>创建证据优先的分析任务</button>
  </form>
}

function Gate({ run }) {
  const labels = { blocked: '已阻断', review_required: '等待人工审核', ready: '可正式发布' }
  return <span className={`gate ${run.gate_status}`}>{labels[run.gate_status] || run.gate_status}</span>
}

function UploadSource({ runId, refresh }) {
  const [busy, setBusy] = useState(false); const [error, setError] = useState(''); const [webUrl, setWebUrl] = useState('')
  const upload = async (event) => {
    const file = event.target.files?.[0]; if (!file) return
    setBusy(true); setError('')
    const form = new FormData(); form.append('file', file)
    try {
      const response = await fetch(`/api/analyses/${runId}/sources/upload`, { method: 'POST', body: form })
      if (!response.ok) throw new Error((await response.json()).detail)
      await refresh()
    } catch (err) { setError(err.message) } finally { setBusy(false); event.target.value = '' }
  }
  const capture = async event => { event.preventDefault(); if (!webUrl) return; setBusy(true); setError(''); try { await api(`/analyses/${runId}/sources/web`, { method: 'POST', body: JSON.stringify({ schema_version: '1.0', kind: 'secondary_web', url: webUrl, title: '网页研究快照' }) }); setWebUrl(''); await refresh() } catch (err) { setError(err.message) } finally { setBusy(false) } }
  return <section className="upload"><h3>研究来源</h3><p>上传年报、20-F/10-K 或正式市场披露 PDF。任何公开网页均可保存；系统会标记一手、待核验公司 IR 或二手/小众来源，后二者默认不能单独用于龟龟计算。</p><label className="file-button">{busy ? '正在提取…' : '上传 PDF'}<input type="file" accept="application/pdf" disabled={busy} onChange={upload}/></label><form className="web-source" onSubmit={capture}><input type="url" required placeholder="任意公开网页 URL（将自动标记可信度）" value={webUrl} onChange={e => setWebUrl(e.target.value)} /><button disabled={busy}>保存网页快照</button></form>{error && <p className="error">{error}</p>}</section>
}

function EvidenceList({ evidence, sources }) {
  const sourceMap = useMemo(() => Object.fromEntries(sources.map(s => [s.id, s])), [sources])
  return <section><h3>证据链 <small>{evidence.length} 个证据块</small></h3>{evidence.length === 0 ? <Empty text="尚未提取证据。"/> : <div className="evidence-list">{evidence.map(item => <details key={item.id}><summary>p.{item.page || '—'} · {sourceMap[item.source_id]?.title || '来源'} <code>{item.id.slice(0, 8)}</code></summary><p>{item.text}</p><footer>字符 {item.char_start}–{item.char_end} · 提取质量：{item.extraction_quality}</footer></details>)}</div>}</section>
}

function ClaimList({ claims, reviews, runId, refresh }) {
  const byTarget = Object.fromEntries(reviews.filter(r => r.target_type === 'claim').map(r => [r.target_id, r]))
  const review = async (claimId, decision) => {
    const reason = window.prompt(decision === 'waive' ? '填写豁免理由（必填，写入审计记录）：' : '填写审核意见：')
    if (!reason) return
    await api(`/analyses/${runId}/claims/${claimId}/review`, { method: 'POST', body: JSON.stringify({ decision, reason }) }); refresh()
  }
  return <section><h3>研究声明与人工确认</h3>{claims.length === 0 ? <Empty text="模型或人工尚未提交带证据的研究声明。无声明时无法生成策略信号。"/> : claims.map(claim => <article className="claim" key={claim.id}><header><b>{claim.claim_type}</b><span>{claim.confidence} 置信度</span><span className={claim.verification_status}>{claim.verification_status}</span></header><p>{claim.text}</p><footer>证据 {JSON.parse(claim.evidence_ids_json).map(id => id.slice(0, 8)).join(', ') || '—'} · {byTarget[claim.id] ? `人工：${byTarget[claim.id].decision}` : '尚未人工确认'}</footer>{!byTarget[claim.id] && claim.verification_status === 'verified' && <div className="actions"><button onClick={() => review(claim.id, 'approve')}>确认</button><button className="subtle" onClick={() => review(claim.id, 'reject')}>拒绝</button><button className="subtle" onClick={() => review(claim.id, 'waive')}>豁免</button></div>}</article>)}</section>
}

function ResearchPanel({ researchOutput, reviews, runId, refresh }) {
  const [error, setError] = useState('')
  if (!researchOutput) return <section><h3>六维商业质量与模型建议</h3><Empty text="尚未生成 D1–D6 研究；可直接运行完整龟龟研究。" /></section>
  let research
  try { research = JSON.parse(researchOutput.data_json) } catch { return <section><h3>六维商业质量与模型建议</h3><Empty text="研究产物无法读取。" /></section> }
  const review = async decision => {
    const reason = window.prompt('填写人工确认、拒绝或豁免理由：')
    if (!reason) return
    try { await api(`/analyses/${runId}/research/review`, { method: 'POST', body: JSON.stringify({ decision, reason }) }); await refresh() } catch (err) { setError(err.message) }
  }
  const reviewRecord = reviews.find(item => item.target_type === 'research_output' && item.target_id === researchOutput.id)
  const labels = { buy: '买入', watch: '观察', avoid: '规避', wait_for_validation: '等待验证' }
  return <section className="research-panel"><h3>六维商业质量与模型建议</h3><p>{research.executive_summary}</p><div className="dimension-grid">{research.dimensions.map(d => <article className="dimension" key={d.key}><b>{d.key} · {d.title}</b><span>{d.rating} · {d.status}</span><p>{d.summary}</p></article>)}</div><article className="recommendation"><b>模型研究建议（待人工确认）</b><h4>{labels[research.recommendation.action] || research.recommendation.action}</h4><p>{research.recommendation.conclusion}</p>{research.recommendation.divergence_from_turtle && <p>与龟龟信号的分歧：{research.recommendation.divergence_from_turtle}</p>}<p>状态：{research.recommendation.status} · 置信度：{research.recommendation.confidence}</p></article><p>人工审核：{reviewRecord ? reviewRecord.decision : '尚未确认'}</p>{!reviewRecord && <div className="actions"><button onClick={() => review('approve')}>确认整份研究建议</button><button className="subtle" onClick={() => review('reject')}>拒绝</button><button className="subtle" onClick={() => review('waive')}>豁免</button></div>}{error && <p className="error">{error}</p>}<a href={`/api/analyses/${runId}/qualitative-report`} target="_blank">下载完整 D1–D6 商业质量报告</a></section>
}

function TurtleSnapshotPanel({ runId, snapshot, refresh }) {
  const [value, setValue] = useState(snapshot?.data_json || '')
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => { setValue(snapshot?.data_json || '') }, [snapshot?.id])
  const save = async event => {
    event.preventDefault(); setError('')
    try {
      const saved = await api(`/analyses/${runId}/turtle-snapshot`, { method: 'PUT', body: value })
      setPreview(saved.result); await refresh()
    } catch (err) { setError(err.message) }
  }
  const loadPreview = async () => { try { setPreview((await api(`/analyses/${runId}/turtle-preview`)).result); setError('') } catch (err) { setError(err.message) } }
  return <section className="turtle-snapshot"><h3>龟龟计算快照</h3><p>粘贴由已验证事实整理出的版本化 JSON。系统会校验所列 supporting_fact_ids，并仅由 Python 计算 AA、GG、门槛、估值与仓位。</p><form onSubmit={save}><textarea required value={value} onChange={e => setValue(e.target.value)} placeholder={'{"company_name":"...","currency":"CNY","market_cap_mm":0,"current_price":0,"total_shares_mm":0,"risk_free_rate_pct":0,"annuals":[...],"supporting_fact_ids":["..."]}'} /><div className="actions"><button>校验并保存快照</button>{snapshot && <button type="button" className="subtle" onClick={loadPreview}>查看当前计算结果</button>}</div></form>{error && <p className="error">{error}</p>}{preview && <div className="notice"><b>规则 v{preview.rule_version}</b>：GG {preview.penetration_return_pct?.toFixed(2) ?? '数据不足'}% ／ 门槛 {preview.threshold_pct.toFixed(2)}% ／ 安全边际 {preview.safety_margin_pct?.toFixed(2) ?? '数据不足'} pct ／ <b>{preview.position_advice}</b></div>}</section>
}

function Empty({ text }) { return <p className="empty">{text}</p> }

function ModelSettings() {
  const [settings, setSettings] = useState(null); const [message, setMessage] = useState('')
  useEffect(() => { api('/settings/model').then(setSettings).catch(err => setMessage(err.message)) }, [])
  if (!settings) return <section><h2>模型设置</h2><p>{message || '正在加载…'}</p></section>
  const change = (key, value) => setSettings(current => ({ ...current, [key]: value }))
  const save = async event => { event.preventDefault(); try { setSettings(await api('/settings/model', { method: 'PUT', body: JSON.stringify(settings) })); setMessage('已保存。密钥仅从指定环境变量读取，不写入数据库。') } catch (err) { setMessage(err.message) } }
  const claudeGateway = settings.provider === 'anthropic'
  const deepseek = settings.provider === 'deepseek'
  const chooseProvider = value => { const presets = value === 'deepseek' ? { provider: value, api_base: 'https://api.deepseek.com', api_key_env: 'DEEPSEEK_API_KEY', primary_model: 'deepseek-v4-flash' } : { provider: value }; setSettings(current => ({ ...current, ...presets })) }
  return <section className="settings"><h2>模型设置</h2><p>主模型只能生成带引用的 JSON；复核模型独立判断引用是否支持声明。模型没有发布或交易权限。</p><form className="new-analysis" onSubmit={save}><label>提供商<select value={settings.provider} onChange={e => chooseProvider(e.target.value)}><option value="openai_compatible">OpenAI-compatible</option><option value="deepseek">DeepSeek（官方）</option><option value="anthropic">Anthropic Claude</option></select></label><label>{claudeGateway ? 'Claude API 服务端点（官方可留空）' : deepseek ? 'DeepSeek API 地址' : 'API 地址（OpenAI-compatible）'}<input value={settings.api_base || ''} placeholder={claudeGateway ? 'https://one.iflytek.com/api/llm/console/chat' : deepseek ? 'https://api.deepseek.com' : 'https://api.openai.com/v1'} onChange={e => change('api_base', e.target.value || null)} /></label>{claudeGateway && <small>兼容 Claude 的服务端点不要以 / 结尾；系统会自动调用 /v1/messages。</small>}{deepseek && <small>将使用 reasoning_effort=high 和 thinking.enabled，默认模型为 deepseek-v4-flash。</small>}<label>密钥环境变量<input value={settings.api_key_env} onChange={e => change('api_key_env', e.target.value)} /></label><label>主分析模型<input value={settings.primary_model} placeholder="gpt-4.1-mini / deepseek-v4-flash / claude…" onChange={e => change('primary_model', e.target.value)} /></label><label>独立复核模型<input value={settings.verifier_model} placeholder="建议使用独立模型或第二次调用" onChange={e => change('verifier_model', e.target.value)} /></label><button>保存设置</button></form>{message && <p className="notice">{message}</p>}</section>
}

function AnalysisView({ runId, onBack }) {
  const [detail, setDetail] = useState(null); const [events, setEvents] = useState([]); const [error, setError] = useState('')
  const refresh = async () => { try { setDetail(await api(`/analyses/${runId}`)) } catch (err) { setError(err.message) } }
  useEffect(() => { refresh(); const stream = new EventSource(`/api/analyses/${runId}/events`); stream.addEventListener('progress', e => { setEvents(current => [...current.slice(-49), JSON.parse(e.data)]); refresh() }); return () => stream.close() }, [runId])
  const finalize = async () => { try { const output = await api(`/analyses/${runId}/finalize`, { method: 'POST' }); window.open(output.report_url, '_blank'); refresh() } catch (err) { setError(err.message) } }
  const analyze = async () => { try { await api(`/analyses/${runId}/analyze`, { method: 'POST' }); setError('') } catch (err) { setError(err.message) } }
  const runFull = async () => { try { await api(`/analyses/${runId}/run-full`, { method: 'POST' }); setError('') } catch (err) { setError(err.message) } }
  const searchOfficial = async () => { try { await api(`/analyses/${runId}/research/official-sources`, { method: 'POST' }); setError('') } catch (err) { setError(err.message) } }
  const resolveFollowups = async () => { try { await api(`/analyses/${runId}/research/followups`, { method: 'POST' }); setError('') } catch (err) { setError(err.message) } }
  const importTushare = async () => { try { await api(`/analyses/${runId}/tushare-facts`, { method: 'POST' }); setError(''); refresh() } catch (err) { setError(err.message) } }
  if (!detail) return <main className="loading">正在加载任务…</main>
  const { run, sources, evidence, facts, calculations, claims, reviews, turtle_snapshot, qualitative_research } = detail
  return <main><button className="back" onClick={onBack}>← 所有任务</button><header className="analysis-header"><div><p className="eyebrow">龟龟投资 Agent · {run.market}</p><h1>{run.stock_code}</h1><p>{run.prompt || '未提供额外任务说明'}</p></div><Gate run={run}/></header>
    {error && <p className="error">{error}</p>}
    <div className="notice"><b>研究与发布：</b>{run.gate_status === 'ready' ? '可锁定正式报告。' : '草稿始终会输出模型研究建议；数值策略信号由 Python 计算，正式版仍需人工确认。'}</div>
    <div className="grid two"><UploadSource runId={runId} refresh={refresh}/><section><h3>来源与数据时点</h3>{sources.length ? sources.map(s => <div className="source" key={s.id}><b>{s.title}</b><span>{s.kind} · {s.authority_tier || 'primary'} · {s.calculation_eligible ? '可用于计算' : '仅线索/定性佐证'} · SHA-256 {s.sha256.slice(0, 12)}…</span>{s.caution_note && <small>⚠️ {s.caution_note}</small>}{s.url && <a href={s.url} target="_blank">原始页面</a>}</div>) : <Empty text="尚未添加来源。"/>}{sources.some(s => s.kind === 'market_data') && <button className="subtle" onClick={importTushare}>将 Tushare 快照导入原子事实</button>}</section></div>
    <EvidenceList evidence={evidence} sources={sources}/>
    <section className="agent-action"><div><h3>完整龟龟研究</h3><p>自动采集 Tushare 快照、对存疑项检索白名单官方资料、生成 D1–D6 与护城河研究、执行 Python 龟龟计算，并输出完整报告草稿。</p></div><div className="actions"><button onClick={runFull}>运行完整龟龟研究</button><button className="subtle" disabled={!evidence.length} onClick={resolveFollowups}>处理模型核实待办</button><button className="subtle" disabled={!evidence.length} onClick={searchOfficial}>补充存疑官方资料</button><button className="subtle" disabled={!evidence.length} onClick={analyze}>仅提取与复核</button><a className="button-like subtle" href={`/api/analyses/${runId}/draft-report`} target="_blank">下载完整报告草稿</a></div></section>
    <div className="grid two"><section><h3>已验证事实 <small>{facts.filter(f => f.verified).length}/{facts.length}</small></h3>{facts.length ? facts.map(f => <div className="fact" key={f.id}><b>{f.name}</b><span>{f.value}</span><em>{f.validation_status === 'rejected' ? '已拒绝' : f.verified ? '已验证' : '待验证'}</em></div>) : <Empty text="事实提取将只接受可回链证据的内容。"/>}</section><section><h3>确定性计算 <small>{calculations.length}</small></h3>{calculations.length ? calculations.map(c => <div className="fact" key={c.id}><b>{c.name}</b><span>{c.result} {c.unit}</span><code>{c.formula}</code></div>) : <Empty text="估值、阈值和仓位仅由 Python 计算服务写入。"/>}</section></div>
    <ClaimList claims={claims} reviews={reviews} runId={runId} refresh={refresh}/>
    <ResearchPanel researchOutput={qualitative_research} reviews={reviews} runId={runId} refresh={refresh}/>
    <TurtleSnapshotPanel runId={runId} snapshot={turtle_snapshot} refresh={refresh}/>
    <section><h3>任务事件</h3><div className="events">{events.length ? events.map(e => <p key={e.id}><time>{new Date(e.created_at).toLocaleTimeString()}</time><b>{e.phase}</b>{e.message}</p>) : <Empty text="等待实时事件…"/>}</div></section>
    <footer className="finalize"><button disabled={run.gate_status !== 'ready'} onClick={finalize}>生成并锁定正式研究报告</button><span>报告不会连接券商或执行任何交易。</span></footer>
  </main>
}

function Screening() {
  const [result, setResult] = useState(null); const [error, setError] = useState('')
  const run = async () => { try { setError(''); const job = await api('/screenings', { method: 'POST', body: JSON.stringify({}) }); setResult(job); const timer = setInterval(async () => { const update = await api(`/screenings/${job.id}`); setResult(update); if (update.status === 'completed' || update.status === 'failed') clearInterval(timer) }, 1500) } catch (err) { setError(err.message) } }
  return <section className="screening"><h2>龟龟选股器</h2><p>沿用现有两级、确定性筛选逻辑；大模型不参与排名或分数计算。</p><button onClick={run}>运行默认筛选</button>{error && <p className="error">{error}</p>}{result && <p>任务状态：<b>{result.status}</b>{result.error && ` · ${result.error}`}</p>}{result?.result_json && <p>筛得 {JSON.parse(result.result_json).total} 只标的。</p>}</section>
}

function App() {
  const [runs, setRuns] = useState([]); const [selected, setSelected] = useState(null); const [tab, setTab] = useState('workbench')
  const reload = () => api('/analyses').then(setRuns).catch(() => setRuns([]))
  useEffect(reload, [])
  if (selected) return <AnalysisView runId={selected} onBack={() => { setSelected(null); reload() }} />
  return <main><header className="hero"><div><p className="eyebrow">LOCAL · EVIDENCE-FIRST · NO AUTO-TRADING</p><h1>龟龟投资 Agent</h1><p>以一手披露、确定性计算和人工确认约束模型输出。</p></div><nav><button className={tab === 'workbench' ? 'active' : ''} onClick={() => setTab('workbench')}>工作台</button><button className={tab === 'screening' ? 'active' : ''} onClick={() => setTab('screening')}>选股器</button><button className={tab === 'settings' ? 'active' : ''} onClick={() => setTab('settings')}>模型设置</button></nav></header>{tab === 'settings' ? <ModelSettings/> : tab === 'screening' ? <Screening/> : <><section className="card"><h2>新建研究任务</h2><NewAnalysis onCreated={run => { setRuns(current => [run, ...current]); setSelected(run.id) }}/></section><section><h2>分析历史</h2>{runs.length ? <div className="run-list">{runs.map(run => <button className="run" key={run.id} onClick={() => setSelected(run.id)}><span><b>{run.stock_code}</b><small>{run.market} · {new Date(run.created_at).toLocaleString()}</small></span><Gate run={run}/></button>)}</div> : <Empty text="尚无任务。创建任务后上传一手披露 PDF。"/>}</section></>}</main>
}

createRoot(document.getElementById('root')).render(<App />)
