import {useState,useEffect,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'

type Message={speaker:string,text:string}
type Person={version:number,id:string,name:string,stage:string,fields:{label:string,value:string,status:string,reason:string}[],history:{field:string,value:string,version:number,time:string}[],messages:Message[]}
type Room={messages:Message[],live:boolean,turn:string,stage:string,prompt?:{kind:string,field:string,existing?:string}}
const stage:Record<string,string>={VERIFYING:'Checking details',READY:'Ready',HR:'Ready for HR',DONE:'Complete',REVIEW:'Review needed',INVITED:'Invited'}
const invite=location.hash.slice(1)
const candidate=location.pathname==='/candidate'||!!invite
if(invite)history.replaceState(null,'','/candidate')
async function request(path:string,key:string,data?:object){
 const r=await fetch('/api/'+path,{method:data?'POST':'GET',headers:{'Authorization':'Bearer '+key,'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined})
 if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'Could not load this session.')
 return r.json()
}
document.title=candidate?'HiVe AI · Interview Room':'HiVe AI · Recruiter Workspace'
function Logo(){return <div className="flex items-center gap-2"><img width="36" height="36" alt="" src="/hive.svg"/><strong>HiVe <em>AI</em></strong></div>}
function Header({live=false}){return <header><Logo/><span>{candidate?'Interview Room':'Recruiter Workspace'}</span><small>{live?'Live AI enabled':'Local demo · Offline'}</small></header>}
function Messages({items}:{items:Message[]}){return <div className="flow">{items.map((x,i)=><div key={i} className={x.speaker}><small>{x.speaker==='assistant'?'HiVe':candidate?'You':'Candidate'}</small>{x.text}</div>)}</div>}
function Chat(){
 const [room,set]=useState<Room>(),[busy,wait]=useState(false),[text,input]=useState(''),[error,warn]=useState('')
 const end=useRef<HTMLDivElement>(null)
 async function send(answer?:string|boolean){
   wait(true);warn('')
   try{
    const joining=invite&&!room
    const r=await request(joining?'join':'chat',joining?invite:sessionStorage.hive||'',joining?{}:answer!==undefined?{turn:room?.turn,answer}:undefined)
    if(r.access)sessionStorage.hive=r.access
    set(r);input('')
   }catch(e){warn((e as Error).message)}finally{wait(false)}
 }
 useEffect(()=>{void send()},[])
 useEffect(()=>{end.current?.scrollIntoView({block:'end'})},[room])
 const p=room?.prompt
 return <><Header live={room?.live}/><main className="chat"><div className="eyebrow">CANDIDATE SESSION</div>
 <h1>{room?.stage==='HR'&&!p?'Details checked':room?.stage==='DONE'?'Interview complete':room?.stage==='REVIEW'?'Paused for review':'Your interview'}</h1>
 <p>Use fictional details only. HR can see this conversation, including edits.</p>
 <section aria-live="polite">{room&&<Messages items={room.messages}/>}
 {error&&<p role="alert">{error}</p>}
 {!room&&busy&&<p>Opening your interview…</p>}
 {p&&<div className="reply">{p.kind==='confirm'?<div className="flex gap-3"><button disabled={busy} onClick={()=>send(true)}>Confirm &amp; save</button><button disabled={busy} className="plain" onClick={()=>send(false)}>Edit</button></div>:
 <form onSubmit={e=>{e.preventDefault();if(text.trim()&&!busy)void send(text.trim())}}>
 <input key={room?.turn} autoComplete="off" autoFocus aria-label="Your answer" maxLength={1000} value={text} onChange={e=>input(e.target.value)} placeholder={p.field==='phone'?'+1 202 555 0123':p.field==='address'?'Locality, city, country':'Type your answer…'}/>
 <button disabled={!text.trim()||busy}>Send ↑</button></form>}
 {p.existing&&<button disabled={busy} className="plain mt-2" onClick={()=>send(p.existing!)}>Use saved value</button>}</div>}
 <div ref={end}/></section></main></>
}
function ProfileEditor({person,token,close,saved}:{person:Person|null,token:string,close:()=>void,saved:(id:string)=>Promise<void>}){
 const [busy,wait]=useState(false),[error,warn]=useState('')
 async function submit(e:React.FormEvent<HTMLFormElement>){
   e.preventDefault()
   if(busy)return
   const fields=Object.fromEntries(new FormData(e.currentTarget))
   wait(true)
   try{
     const r=await request('hr/profiles'+(person?'/'+person.id:''),token,{...fields,version:person?.version})
     await saved(r.id)
   }catch(err){warn((err as Error).message)}finally{wait(false)}
 }
 return <section className="editor"><h2>{person?'Edit candidate':'Add candidate'}</h2>
 <p>Use fictional data only. Leave contact details blank to ask the candidate for them.</p>
 <form onSubmit={submit} autoComplete="off">
 {(['name','email','phone','address'] as const).map((field,i)=><label key={field}>{['Full name *','Email','Phone','Address'][i]}
 <input name={field} defaultValue={person?.fields.find(f=>f.label===field)?.value??''} maxLength={[120,250,45,500][i]} required={i===0} placeholder={['Candidate name','name@example.com','+1 202 555 0123','Locality, city, country'][i]}/></label>)}
 {person&&<p>Saving changes closes any active session and invalidates its link. Create a fresh link afterward.</p>}
 {error&&<p role="alert">{error}</p>}
 <div className="line"><button type="button" className="plain" disabled={busy} onClick={close}>Cancel</button><button disabled={busy}>{busy?'Saving…':person?'Save changes':'Add candidate'}</button></div>
 </form></section>
}
function HR(){
 const [editor,edit]=useState<Person|null|undefined>(undefined)
 const [key,auth]=useState(''),[people,set]=useState<Person[]>([]),[id,select]=useState('C001'),[link,share]=useState(''),[error,warn]=useState(''),[live,mode]=useState(false),[copied,copy]=useState(false)
 async function load(){
  try{const data=await request('hr',key.trim());set(data.people);mode(data.live);warn('')}
  catch(e){warn((e as Error).message)}
 }
 useEffect(()=>{if(!people.length)return;const timer=setInterval(load,5000);return()=>clearInterval(timer)},[people.length,key])
 const person=people.find(x=>x.id===id)
 async function issue(){
  if(person?.stage!=='READY'&&!confirm('Replace the previous link and session? The latest conversation will reset. Saved corrections remain.'))return
  try{const r=await request('hr/'+id+'/invite',key.trim(),{});share(location.origin+'/candidate#'+r.invite);copy(false);await load()}catch(e){warn((e as Error).message)}
 }
 return <><Header live={live}/>{!person?<main className="login"><section>
 <div className="eyebrow">HIRING VERIFICATION AI</div><h1>Verify smarter.<br/>Interview better.</h1><p>Enter the private reviewer key. Use fictional data only.</p>
 <form className="mt-5" onSubmit={e=>{e.preventDefault();void load()}}><input type="password" aria-label="HR key" placeholder="Local HR key" value={key} onChange={e=>auth(e.target.value)}/><button>Open →</button></form>
 {error&&<p role="alert">{error}</p>}</section></main>:
 <main><div className="eyebrow">INTERVIEWS / SYNTHETIC PROFILES</div><div className="line"><h1>Candidate details</h1><div className="line"><button disabled={editor!==undefined} onClick={()=>edit(null)}>+ Add candidate</button><button className="plain" onClick={()=>location.reload()}>Sign out</button></div></div>
 <p>Choose a profile to check its saved details. Updates appear every five seconds.</p>{error&&<p role="alert">{error}</p>}
 {editor!==undefined&&<ProfileEditor token={key.trim()} person={editor} close={()=>edit(undefined)} saved={async cid=>{share('');await load();select(cid);edit(undefined)}}/>}
 <div className="layout"><nav>{people.map(x=><button key={x.id} disabled={editor!==undefined} aria-pressed={x.id===id} onClick={()=>{select(x.id);share('')}}><b>{x.name}</b><small>{x.id} · {stage[x.stage]}</small></button>)}</nav>
 <article><section><div className="line"><h2>{person.name}</h2><div className="line"><button disabled={editor!==undefined} className="plain" onClick={()=>{edit(person);window.scrollTo(0,0)}}>Edit candidate</button><button disabled={editor!==undefined} onClick={issue}>Create interview link</button></div></div>
 {link&&person.stage==='INVITED'&&<div className="invite"><p>One use · 15 minutes · Keep this invitation private</p><div className="flex flex-wrap gap-3 mt-2"><a target="_blank" rel="noopener noreferrer" href={link}>Open candidate view</a><button className="plain" onClick={async()=>{try{await navigator.clipboard.writeText(link);copy(true)}catch{window.prompt('Copy link',link)}}}>{copied?'Copied':'Copy link'}</button></div></div>}
 <small className="mt-4">Saved profile · Rule checks</small>
 {person.fields.map(f=><div className="line field" key={f.label}><div><small className="capitalize">{f.label}</small>{f.value||'—'}</div><span className={f.status==='VALID'?'good':'needs'}>{f.reason==='SELF_CONFIRMED'?'Confirmed':f.status==='VALID'?'Checked':f.status.toLowerCase()}</span></div>)}</section>
 <section><h2>Candidate confirmations</h2>{!person.history.length&&<p>No confirmed changes yet.</p>}{person.history.map(x=><div key={x.version} className="field"><small className="capitalize">{x.field} · Revision {x.version} {x.time&&' · '+x.time+' UTC'}</small>{x.value}</div>)}</section>
 <section><h2>Latest conversation</h2>{person.messages.length?<Messages items={person.messages}/>:<p>Waiting for the candidate to join.</p>}</section></article></div></main>}</>
}
createRoot(document.getElementById('root')!).render(candidate?<Chat/>:<HR/>)
