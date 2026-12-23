import {useEffect,useRef,useState} from 'react'
import {Orbit,Plus,MessageSquare,FileText,Upload,Trash2,ArrowUp,Search,Calculator,BookOpen,Menu,X,Copy,Lock,LoaderCircle,CheckCircle2} from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const BASE=(import.meta.env.VITE_API_URL||'').replace(/\/$/,'')
const names={calculator:'Calculator',web_search:'Web search',search_documents:'PDF retrieval'}
const suggestions=[
  {icon:Search,title:'Explore the web',prompt:'Search the web for the latest developments in AI agents.'},
  {icon:Calculator,title:'Solve a calculation',prompt:'Calculate 18% of 45,000 and explain the result.'},
  {icon:BookOpen,title:'Understand a document',prompt:'Summarize the uploaded PDFs and cite the relevant page numbers.'}
]

export default function App(){
  const [token,setToken]=useState(()=>sessionStorage.getItem('orbit-token')||'')
  const [tokenDraft,setTokenDraft]=useState('')
  const [locked,setLocked]=useState(false)
  const [chats,setChats]=useState([])
  const [active,setActive]=useState(null)
  const [messages,setMessages]=useState([])
  const [docs,setDocs]=useState([])
  const [text,setText]=useState('')
  const [status,setStatus]=useState('')
  const [error,setError]=useState('')
  const [config,setConfig]=useState(null)
  const [busy,setBusy]=useState(false)
  const [sidebar,setSidebar]=useState(false)
  const [loading,setLoading]=useState(true)
  const generation=useRef(null), bottom=useRef(null), fileInput=useRef(null)
  const activeRef=useRef(null), working=useRef(false)

  async function request(path,options={},authToken=token){
    const headers={...(options.headers||{})}
    if(authToken) headers['X-Access-Token']=authToken
    const response=await fetch(BASE+path,{...options,headers})
    if(!response.ok){
      if(response.status===401){setLocked(true);throw new Error('Enter the app access token.')}
      const fail=await response.json().catch(()=>({}))
      throw new Error(typeof fail.detail==='string'?fail.detail:'Request failed ('+response.status+').')
    }
    return response
  }
  async function json(path,options={},authToken=token){return (await request(path,options,authToken)).json()}

  async function initialize(authToken){
    setLoading(true);setError('')
    try{
      const settings=await json('/api/config',{},authToken)
      let list=await json('/api/chats',{},authToken)
      if(!list.length){list=[await json('/api/chats',{method:'POST'},authToken)]}
      setConfig(settings);setChats(list);setLocked(false)
      const saved=localStorage.getItem('orbit-active')
      const id=list.find(c=>c.id===saved)?.id||list[0].id
      await openChat(id,authToken)
    }catch(e){setError(e.message)}
    finally{setLoading(false)}
  }
  useEffect(()=>{initialize(token)},[token])
  useEffect(()=>{bottom.current?.scrollIntoView({behavior:'auto'})},[messages,status])
  async function openChat(id,authToken=token){
    activeRef.current=id;setActive(id);setSidebar(false);setMessages([]);setDocs([]);setError('')
    localStorage.setItem('orbit-active',id)
    try{
      const [m,d]=await Promise.all([json('/api/chats/'+id+'/messages',{},authToken),json('/api/chats/'+id+'/documents',{},authToken)])
      if(activeRef.current===id){setMessages(m);setDocs(d)}
    }catch(e){if(activeRef.current===id)setError(e.message)}
  }
  async function refreshChats(){setChats(await json('/api/chats'))}
  async function operate(fn){
    if(working.current)return
    working.current=true;setBusy(true);setError('')
    try{await fn()}catch(e){setError(e.message)}
    finally{working.current=false;setBusy(false);setStatus('')}
  }
  function newChat(){operate(async()=>{const c=await json('/api/chats',{method:'POST'});await refreshChats();await openChat(c.id);setText('')})}
  function chooseChat(id){operate(async()=>{await openChat(id);setText('')})}
  function deleteChat(id){if(!confirm('Delete this conversation and its PDF index?'))return;operate(async()=>{
    await json('/api/chats/'+id,{method:'DELETE'})
    let list=await json('/api/chats')
    if(!list.length)list=[await json('/api/chats',{method:'POST'})]
    setChats(list)
    if(active===id)await openChat(list[0].id)
  })}
  function upload(file){
    if(!file||!active)return
    operate(async()=>{
      if(file.size>10*1024*1024)throw new Error('PDF must be at most 10 MB.')
      setStatus('Indexing PDF…')
      const body=new FormData();body.append('file',file)
      await json('/api/chats/'+active+'/documents',{method:'POST',body})
      setDocs(await json('/api/chats/'+active+'/documents'))
    })
  }
  function removeDoc(id){if(!confirm('Remove this PDF from the knowledge base?'))return;operate(async()=>{
    await json('/api/chats/'+active+'/documents/'+id,{method:'DELETE'})
    setDocs(await json('/api/chats/'+active+'/documents'))
  })}
  function send(question=text){
    question=question.trim()
    if(!question||!active||working.current)return
    operate(async()=>{
      const original=messages
      const id=active, controller=new AbortController()
      generation.current=controller
      setText('');setStatus('Connecting…')
      setMessages([...original,{role:'user',content:question},{role:'assistant',content:'',tools:[]}])
      let answer='',used=[],done=false
      const update=()=>setMessages([...original,{role:'user',content:question},{role:'assistant',content:answer,tools:[...used]}])
      try{
        const response=await request('/api/chats/'+id+'/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:question}),signal:controller.signal})
        const reader=response.body.getReader(), decoder=new TextDecoder()
        let pending=''
        function process(line){
          if(!line.trim())return
          const event=JSON.parse(line)
          if(event.type==='token'){answer+=event.text;setStatus('Writing response…');update()}
          else if(event.type==='reset'){answer='';update()}
          else if(event.type==='status')setStatus(event.message)
          else if(event.type==='tool'){used.push(event.name);setStatus('Using '+(names[event.name]||event.name)+'…');update()}
          else if(event.type==='done'){answer=event.answer;used=event.tools||[];done=true;update()}
          else if(event.type==='error')throw new Error(event.message)
        }
        try{
          while(true){
            const result=await reader.read()
            if(result.done)break
            pending+=decoder.decode(result.value,{stream:true})
            const lines=pending.split('\n');pending=lines.pop();lines.forEach(process)
          }
          pending+=decoder.decode();if(pending.trim())process(pending)
          if(!done)throw new Error('The connection closed before the response finished.')
        }finally{await reader.cancel().catch(()=>{})}
        await refreshChats()
      }catch(e){
        // The server commits only complete responses; reload any committed turn.
        try{setMessages(await json('/api/chats/'+id+'/messages'))}catch{setMessages(original)}
        setText(question)
        if(e.name==='AbortError')setError('Stopped. The server may need a moment to release the current operation.')
        else throw e
      }finally{generation.current=null}
    })
  }
  const current=chats.find(c=>c.id===active)
  if(locked)return <div className="login"><div className="login-card"><Orbit size={42}/><h1>Orbit workspace</h1><p>This deployment is protected. Enter the access token configured on the server.</p><form onSubmit={e=>{e.preventDefault();sessionStorage.setItem('orbit-token',tokenDraft);if(tokenDraft===token)initialize(tokenDraft);else setToken(tokenDraft)}}><input type="password" autoComplete="current-password" value={tokenDraft} onChange={e=>setTokenDraft(e.target.value)} placeholder="Access token" required/><button className="primary"><Lock size={16}/> Unlock workspace</button></form>{error&&<p className="error">{error}</p>}</div></div>
  return <div className="app-shell">
    {sidebar&&<button className="scrim" aria-label="Close menu" onClick={()=>setSidebar(false)}/>}
    <aside className={sidebar?'sidebar open':'sidebar'}>
      <div className="brand"><span className="logo"><Orbit size={25}/></span><div><strong>Orbit</strong><small>AGENT WORKSPACE</small></div><button className="mobile-close icon-button" onClick={()=>setSidebar(false)} aria-label="Close menu"><X size={20}/></button></div>
      <button className="primary new-chat" disabled={busy||loading} onClick={newChat}><Plus size={19}/> New conversation</button>
      <div className="side-section"><h2>Conversations</h2><div className="threads">
        {chats.map(chat=><div className={'thread '+(active===chat.id?'selected':'')} key={chat.id}><button disabled={busy} onClick={()=>chooseChat(chat.id)}><MessageSquare size={16}/><span>{chat.title}</span></button><button className="icon-button delete" disabled={busy} aria-label={'Delete '+chat.title} onClick={()=>deleteChat(chat.id)}><Trash2 size={15}/></button></div>)}
      </div></div>
      <div className="side-section knowledge"><h2>Knowledge base</h2><p>PDFs stay within this conversation.</p>
        <input ref={fileInput} type="file" accept=".pdf,application/pdf" hidden onChange={e=>{upload(e.target.files[0]);e.target.value=''}}/>
        <button className="upload" disabled={!active||busy||loading} onClick={()=>fileInput.current.click()}><Upload size={18}/><span>Add a PDF<small>Up to 10 MB · 100 pages</small></span></button>
        {docs.length===0?<p className="muted small">No documents indexed.</p>:<div className="documents">{docs.map(d=><div key={d.id} className="document"><FileText size={19}/><span>{d.filename}<small>{d.chunks} chunks</small></span><button className="icon-button" disabled={busy} aria-label={'Remove '+d.filename} onClick={()=>removeDoc(d.id)}><Trash2 size={14}/></button></div>)}</div>}
      </div>
      <footer className="side-footer"><span className="dot"/><span>LangGraph · ChromaDB<br/><small>SQLite conversation memory</small></span></footer>
    </aside>
    <main className="workspace">
      <header><button className="menu icon-button" onClick={()=>setSidebar(true)} aria-label="Open menu"><Menu size={23}/></button><div><strong>{current?.title||'Orbit assistant'}</strong><small>{docs.length} indexed {docs.length===1?'document':'documents'}</small></div><span className="model-pill"><span className="dot"/>{config?.model||'Gemini'}</span></header>
      <section className="conversation" aria-label="Conversation" aria-live="polite">
        {loading?<div className="empty"><LoaderCircle className="spin" size={32}/><p>Connecting to the workspace…</p></div>:messages.length===0?<div className="empty">
          <div className="hero-icon"><Orbit size={45}/></div><h1>What are we exploring?</h1><p>Ask a question, research the web, solve calculations, or unlock insights from your PDFs.</p>
          <div className="suggestions">{suggestions.map(({icon:Icon,title,prompt})=><button key={title} disabled={busy||!active} onClick={()=>send(prompt)}><Icon size={22}/><strong>{title}</strong><span>{prompt}</span></button>)}</div>
        </div>:<div className="message-list">{messages.map((m,i)=><article key={i} className={'message '+m.role}>
          <div className="avatar">{m.role==='assistant'?<Orbit size={20}/>:'You'}</div><div className="message-body"><strong className="author">{m.role==='assistant'?'Orbit':'You'}</strong>
          {!!m.tools?.length&&<div className="tool-list">{m.tools.map((tool,j)=><span key={j}><CheckCircle2 size={13}/>{names[tool]||tool}</span>)}</div>}
          {m.role==='assistant'?<ReactMarkdown remarkPlugins={[remarkGfm]} components={{img:()=>null,a:({node,...props})=><a {...props} target="_blank" rel="noopener noreferrer"/>}}>{m.content}</ReactMarkdown>:<div className="user-content">{m.content}</div>}
          {m.role==='assistant'&&m.content&&<button className="icon-button copy" aria-label="Copy response" onClick={()=>navigator.clipboard.writeText(m.content).catch(()=>setError('Clipboard unavailable.'))}><Copy size={15}/></button>}</div>
        </article>)}</div>}
        <div ref={bottom}/>
      </section>
      <div className="composer-wrap">
        {error&&<div role="alert" className="error">{error}<button className="icon-button" onClick={()=>setError('')} aria-label="Dismiss error"><X size={16}/></button></div>}
        {config&&!config.configured&&<div className="notice">Set GOOGLE_API_KEY in the backend environment to enable chat.</div>}
        {status&&<div className="status"><LoaderCircle className="spin" size={16}/>{status}</div>}
        <form className="composer" onSubmit={e=>{e.preventDefault();send()}}>
          <textarea aria-label="Your message" placeholder="Ask Orbit anything…" rows={2} maxLength={8000} value={text} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send()}}}/>
          <div className="composer-bottom"><small>Enter to send · Shift+Enter for a new line</small>{generation.current?<button type="button" className="send" aria-label="Stop generating" onClick={()=>generation.current?.abort()}><X size={20}/></button>:<button className="send" aria-label="Send message" disabled={busy||loading||!active||!text.trim()}><ArrowUp size={21}/></button>}</div>
        </form>
        <p className="disclaimer">AI can make mistakes. Verify important information. Don’t upload confidential documents.</p>
      </div>
    </main>
  </div>
}
