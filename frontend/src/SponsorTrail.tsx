import { Flag, Check, Mountain } from "lucide-react"
import type { Profile } from "./api"
import bear from "./assets/bear-mascot.png"

export function SponsorTrail({ tasks, busy, check }: {tasks: Profile["tasks"], busy: boolean, check: (id: number) => void}) {
  const goal = 12
  const progress = tasks.filter(task => task.done).length
  return <section className="sponsor-trail">
    <div className="section-title"><div><h2>Тропа спонсоров</h2><p>Подтверждённые подписки</p></div><b>{Math.min(progress, goal)} / {goal}</b></div>
    <div className="trail-map" aria-hidden="true">
      <svg viewBox="0 0 330 70" preserveAspectRatio="none"><path className="trail-mountain" d="m0 59 40-26 25 16 51-43 42 35 22-14 28 20 37-39 45 38 40-21"/><path className="trail-path" d="M10 55 Q75 13 120 44 T230 36 Q270 12 309 29"/></svg>
      {Array.from({length:goal},(_,i)=><i key={i} className={i<progress?"reached":""} style={{left:`${3 + i*7.8}%`,top:`${[77,58,48,45,53,63,65,61,48,36,31,34][i]}%`}}/>)}
      <img src={bear} alt=""/>
    </div>
    <p className="trail-note"><Flag size={14}/> Мишка за 12 подписок · выдача пока закрыта</p>
    {tasks.length ? <ul>{tasks.map(task=><li key={task.id}><div><a href={task.url} target="_blank" rel="noreferrer">{task.title}</a><small>+{task.reward} к балансу попыток</small></div><button type="button" disabled={busy||task.done} onClick={()=>check(task.id)}>{task.done?<><Check size={14}/> Зачтено</>:"Проверить"}</button></li>)}</ul> : <p className="trail-empty"><Mountain size={17}/> Сейчас нет активных каналов</p>}
  </section>
}
