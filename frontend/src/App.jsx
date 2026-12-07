import React, { useCallback, useEffect, useState } from 'react'

const PAGES = ["链眉栏", "目标匣", "符号簿", "重定位笺", "序空洞搁置", "映像本", "段映轨", "装载谱", "链核位"]
const LIST_MAP = {
  目标匣: '目标匣',
  符号簿: '符号簿',
  重定位笺: '重定位笺',
  序空洞搁置: null,
  映像本: '映像本',
  段映轨: '段映轨',
  装载谱: '装载谱',
  链核位: null,
  链眉栏: null,
}

function 读错(err) {
  let raw = err?.message || String(err || '')
  if (raw.startsWith('Error: ')) raw = raw.slice(7)
  try {
    const j = JSON.parse(raw)
    const d = j.detail
    if (typeof d === 'string') {
      if (d === 'Not Found') return '接口不存在或路径写错了'
      return d
    }
    if (Array.isArray(d) && d[0]?.msg) return d.map((x) => x.msg).join('；')
    if (j.错码) return String(j.错码)
  } catch (_) { /* 非 JSON */ }
  if (/not found/i.test(raw)) return '接口不存在或路径写错了'
  return raw || '请求失败'
}

async function api(path, opts) {
  const r = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}

function 回执文案(path, r) {
  if (!r || typeof r !== 'object') return String(r)
  if (r.ok === false) return `未成：${r.错码 || '未知原因'}`
  if (path.includes('链面清匣')) return '链面已清匣。目标与映像归空。'
  if (path.includes('纳入目标件')) return `目标件 ${r.件名 || ''} 已入（${r.件号 || ''}）。`
  if (path.includes('归并符号')) return `归并 ${r.归并数 ?? 0} 个符号。`
  if (path.includes('写重定位')) return `重定位笺 ${r.笺号 || ''} 已写 → ${r.址值 || '—'}`
  if (path.includes('落盘映像')) return `映像 ${r.像号 || ''} 已落，入口 ${r.入口址 || '—'}`
  if (path.includes('钉段映轨')) return `段映轨 ${r.轨号 || ''} 已钉。`
  if (path.includes('抽装载谱')) return `装载谱 ${r.谱号 || ''} 已抽。`
  if (path.includes('打半截链票')) return '已打半截链票，链核位会未齐。'
  if (path.includes('空洞清匣')) return '序空洞专簿、写址流水已清匣。'
  if (path.includes('空洞注入跳号')) return `已注入跳号：来序 ${r.来序 ?? '—'}，缺口序 ${r.缺口序 ?? '—'}，空洞证 ${r.证号 ?? '—'}（写址已搁置）。`
  if (path.includes('空洞证半写')) return `空洞证 ${r.证号} 已砍半落账（态=${r.态}），待拉起对账回空。`
  if (path.includes('空洞恢复对账')) return `恢复对账完成：作废残证 ${r.作废数 ?? 0} 张，水位已回翻。`
  if (path.includes('空洞补洞')) {
    if (Array.isArray(r.补写)) return `补洞至指定序完成，补写 ${r.补写.length} 条，全绿。`
    return `补洞完成：补序 ${r.补的序 ?? '—'}（${r.事件 === '补洞' ? '洞证已闭' : '正序'}）。`
  }
  if (path.includes('导出缺口账')) return `缺口账已导出：${r.行数 ?? 0} 行 → ${r.导出路径 ?? ''}`
  return '操作完成。'
}

export default function App() {
  const [page, setPage] = useState('链眉栏')
  const [概, set概] = useState(null)
  const [rows, setRows] = useState([])
  const [核, set核] = useState(null)
  const [msg, setMsg] = useState('')
  const [bad, setBad] = useState(false)
  // 序空洞搁置袋：缺口账分页同屏 + 链核拼列 + 操作表单
  const [洞账, set洞账] = useState(null)
  const [洞核, set洞核] = useState(null)
  const [洞页, set洞页] = useState(1)
  const [洞像, set洞像] = useState('像-空洞屏')
  const [洞缺口, set洞缺口] = useState(2)
  const [洞冲序, set洞冲序] = useState(3)
  const [洞至序, set洞至序] = useState(3)

  const refresh = useCallback(async () => {
    const g = await api('/api/链况览')
    set概(g)
    if (page === '链核位') {
      set核(await api('/api/链核位'))
      setRows([])
    } else if (page === '序空洞搁置') {
      setRows([])
      set核(null)
      const [账, 核洞] = await Promise.all([
        api(`/api/缺口账?页=${洞页}&每页=5`),
        api('/api/空洞链核位'),
      ])
      set洞账(账)
      set洞核(核洞)
    } else if (LIST_MAP[page]) {
      setRows(await api('/api/列表/' + LIST_MAP[page]))
      set核(null)
      if (page === '重定位笺') {
        api('/api/空洞链核位').then(set洞核).catch(() => set洞核(null))
      } else {
        set洞核(null)
      }
    } else {
      setRows([])
      set核(null)
    }
  }, [page, 洞页])

  useEffect(() => {
    refresh()
      .then(() => { setBad(false) })
      .catch((e) => { setBad(true); setMsg(读错(e)) })
  }, [refresh])

  async function act(path, body) {
    setMsg('')
    setBad(false)
    try {
      const r = await api(path, { method: 'POST', body: body ? JSON.stringify(body) : undefined })
      setMsg(回执文案(path, r))
      await refresh()
    } catch (e) {
      setBad(true)
      setMsg(读错(e))
    }
  }

  const cols = rows[0] ? Object.keys(rows[0]) : []
  const 洞开证 = (洞核?.空洞位 || []).filter((x) => x.空洞证 === '有')
  const 洞账列 = ['空洞证号', '像号', '缺口序', '证态', '笺号', '笺态', '造时']

  async function 洞动作(path, body) {
    await act(path, body)
    await refresh()
  }

  return (
    <div className="shell">
      <aside className="rail" aria-label="主链导航">
        <div className="rail-brand">
          <div className="mark">链</div>
          <div>
            <div className="brand">链装</div>
            <div className="sub">linkload</div>
          </div>
        </div>
        <nav className="rail-nav">
          {PAGES.map((p) => (
            <button key={p} className={`rail-item${page === p ? ' active' : ''}`} onClick={() => setPage(p)}>
              {p}
            </button>
          ))}
        </nav>
      </aside>

      <div className="stage">
        <header className="top">
          <h1 className="headline">链装</h1>
          <p className="tagline">目标入匣、符号归并、重定位写址、映像落盘；符号簿与映像本同票可核。</p>
        </header>

        <main className="main">
          <section className="panel">
            <h2>水位</h2>
            <div className="stats">
              <div className="stat"><b>{概?.件入 ?? '—'}</b><span>件入</span></div>
              <div className="stat"><b>{概?.符定 ?? '—'}</b><span>符定</span></div>
              <div className="stat"><b>{概?.笺写 ?? '—'}</b><span>笺写</span></div>
              <div className="stat"><b>{概?.像落 ?? '—'}</b><span>像落</span></div>
              <div className="stat"><b>{概?.轨成 ?? '—'}</b><span>轨成</span></div>
              <div className="stat"><b>{概?.谱行 ?? '—'}</b><span>谱行</span></div>
            </div>
          </section>

          <section className="panel">
            <h2>{page}</h2>
            <div className="actions">
              <button className="act" onClick={() => act('/api/链面清匣')}>链面清匣</button>
              <button className="act" onClick={() => act('/api/纳入目标件', { 件名: 'boot.o' })}>纳入目标件</button>
              <button className="act" onClick={() => act('/api/归并符号')}>归并符号</button>
              <button className="act" onClick={() => act('/api/写重定位')}>写重定位</button>
              <button className="act" onClick={() => act('/api/落盘映像')}>落盘映像</button>
              <button className="act" onClick={() => act('/api/钉段映轨')}>钉段映轨</button>
              <button className="act" onClick={() => act('/api/抽装载谱')}>抽装载谱</button>
              <button className="act warn" onClick={() => act('/api/打半截链票')}>打半截链票</button>
            </div>
            {msg ? <div className={`msg${bad ? ' bad' : ' ok'}`}>{msg}</div> : null}

            {page === '链核位' && 核 ? (
              <div className="核格">
                <div className="cell">核对位 <strong>{核.核对位}</strong></div>
                <div className="cell">件入 <strong>{核.件入}</strong></div>
                <div className="cell">符定 <strong>{核.符定}</strong></div>
                <div className="cell">像落 <strong>{核.像落}</strong></div>
                <div className="cell">半截脏 <strong>{核.半截脏 ? '是' : '否'}</strong></div>
                {(核.空洞位 || []).length ? (
                  <div className="cell wide">序空洞位
                    <strong>{核.空洞位.some((x) => x.空洞证 === '有') ? '有洞搁置' : '无洞'}</strong>
                    <span className="洞位摘要">
                      {核.空洞位.filter((x) => x.空洞证 === '有').map((x) =>
                        `${x.像号}@缺口${x.缺口序}(${x.证号})`).join('；') || '缺口账平'}
                    </span>
                  </div>
                ) : null}
              </div>
            ) : null}

            {page === '重定位笺' && 洞开证.length ? (
              <div className="洞条" role="alert">
                <div className="洞条-title">⚠ 先露空洞证：序空洞搁置已挂起写址</div>
                {洞开证.map((x) => (
                  <div className="洞条-row" key={x.证号 || x.像号}>
                    <span>空洞证 <b>{x.证号}</b></span>
                    <span>像号 <b>{x.像号}</b></span>
                    <span>缺口序 <b>{x.缺口序}</b></span>
                    <span>笺态 <b>{x.笺态 || '—'}</b></span>
                    <span>闸态 <b>{x.闸态}</b></span>
                  </div>
                ))}
                <button className="act warn" onClick={() => setPage('序空洞搁置')}>
                  前往序空洞搁置补洞 / 对账
                </button>
              </div>
            ) : null}

            {page === '序空洞搁置' ? (
              <div className="洞袋">
                <div className="洞控">
                  <label>像号
                    <input value={洞像} onChange={(e) => set洞像(e.target.value)} />
                  </label>
                  <label>缺口序
                    <input type="number" min="1" value={洞缺口}
                      onChange={(e) => set洞缺口(e.target.value)} />
                  </label>
                  <label>冲写序
                    <input type="number" min="1" value={洞冲序}
                      onChange={(e) => set洞冲序(e.target.value)} />
                  </label>
                  <label>补至序
                    <input type="number" min="1" value={洞至序}
                      onChange={(e) => set洞至序(e.target.value)} />
                  </label>
                </div>
                <div className="actions">
                  <button className="act" onClick={() => 洞动作('/api/空洞清匣')}>空洞清匣</button>
                  <button className="act" onClick={() => 洞动作('/api/空洞注入跳号',
                    { 像号: 洞像, 缺口序: Number(洞缺口), 跳至序: Number(洞冲序) })}>
                    注入跳号(搁)
                  </button>
                  <button className="act warn" onClick={() => 洞动作('/api/空洞写址',
                    { 像号: 洞像, 序: Number(洞冲序) })}>
                    无证/有证冲写
                  </button>
                  <button className="act" onClick={() => 洞动作('/api/空洞证半写',
                    { 像号: 洞像, 缺口序: Number(洞缺口) })}>
                    空洞证半写
                  </button>
                  <button className="act" onClick={() => 洞动作('/api/空洞恢复对账')}>
                    拉起对账(回空)
                  </button>
                  <button className="act" onClick={() => 洞动作('/api/空洞补洞', { 像号: 洞像 })}>
                    补当前缺口
                  </button>
                  <button className="act" onClick={() => 洞动作('/api/空洞补洞',
                    { 像号: 洞像, 至序: Number(洞至序) })}>
                    补洞至{洞至序}
                  </button>
                  <button className="act" onClick={() => 洞动作('/api/导出缺口账', {})}>
                    导出缺口账
                  </button>
                </div>

                <h3 className="洞表题">缺口账 · 缺口序与笺态同屏（可翻）</h3>
                {洞账?.行?.length ? (
                  <>
                    <table className="洞表">
                      <thead>
                        <tr>{洞账列.map((c) => <th key={c}>{c}</th>)}</tr>
                      </thead>
                      <tbody>
                        {洞账.行.map((r, i) => (
                          <tr key={r.空洞证号 || i} className={r.证态 === '洞' ? 'row-hole'
                            : r.证态 === '半' ? 'row-torn' : r.证态 === '废' ? 'row-dead' : 'row-ok'}>
                            {洞账列.map((c) => <td key={c}>{String(r[c] ?? '—')}</td>)}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    <div className="pager">
                      <button className="act" disabled={洞账.页 <= 1}
                        onClick={() => set洞页((p) => Math.max(1, p - 1))}>上一页</button>
                      <span>第 {洞账.页} / {洞账.总页} 页 · 共 {洞账.总数} 行（每页 {洞账.每页}）</span>
                      <button className="act" disabled={洞账.页 >= 洞账.总页}
                        onClick={() => set洞页((p) => Math.min(洞账.总页, p + 1))}>下一页</button>
                    </div>
                  </>
                ) : <p className="empty">缺口账尚无行：先「注入跳号」或载入夹具剧本。</p>}

                <h3 className="洞表题">链核位拼列（像号 · 空洞证有无 · 缺口序 · 笺态）</h3>
                {洞核?.空洞位?.length ? (
                  <table className="洞表">
                    <thead>
                      <tr>{['像号', '空洞证', '证号', '缺口序', '笺号', '笺态', '闸态', '序水位'].map((c) => <th key={c}>{c}</th>)}</tr>
                    </thead>
                    <tbody>
                      {洞核.空洞位.map((x, i) => (
                        <tr key={x.像号 || i} className={x.空洞证 === '有' ? 'row-hole' : 'row-ok'}>
                          {['像号', '空洞证', '证号', '缺口序', '笺号', '笺态', '闸态', '序水位'].map((c) =>
                            <td key={c}>{String(x[c] ?? '—')}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : <p className="empty">暂无链核拼列。</p>}
              </div>
            ) : null}

            {page === '链眉栏' ? (
              <p className="empty">从纳入目标件开始，再归并符号、写重定位、落盘映像；链核位看同票是否齐。</p>
            ) : null}

            {LIST_MAP[page] ? (
              rows.length ? (
                <table>
                  <thead>
                    <tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr>
                  </thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i}>{cols.map((c) => <td key={c}>{String(r[c])}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="empty">尚无行。</p>
            ) : null}
          </section>
        </main>
      </div>
    </div>
  )
}
