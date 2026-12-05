import {InviteFriend, WheelSheet} from "./WheelSheet"
import {GiftStrip} from "./GiftStrip"
import {useEffect,useRef,useState} from "react"
import {Ticket,Clock3,RotateCw,Check,Star} from "lucide-react"
import {tg, type Profile, type Sector} from "./api"
import {PrizeDial,Artwork} from "./PrizeDial"
import {odds,prizeKey,showcaseGifts} from "./giftArt"

export function GiftRoom({u,sectors,angle,busy,reduced,spinning,recovering,left,roll,claim,buy}:{u:Profile;sectors:Sector[];angle:number;busy:boolean;reduced:boolean;spinning:boolean;recovering:boolean;left:number;roll:()=>void;claim:()=>void;buy:()=>void}){
 const canSpin = !busy && (u.balance > 0 || recovering)
 const [pick,select]=useState<number|null>(null)
 const dayList=useRef<HTMLDivElement>(null)
 const days=Array.from({length:21},(_,i)=>i+1)
 const [info,showInfo]=useState<"chance"|"friends"|"balance"|null>(null)
 const total=sectors.reduce((sum,s)=>sum+s.weight,0)
 const giftWeight=sectors.reduce((sum,s)=>sum+((s.kind==="gift"||s.kind==="demo")?s.weight:0),0)
 const chance=(total ? (100*giftWeight/total).toLocaleString("ru-RU",{maximumFractionDigits:6}) : "0")+"%"
 const [day,choose]=useState<number|null>(null)
 const gifts=[...new Map(sectors.filter(s=>s.kind!=="empty").map(s=>[prizeKey(s),s])).values()]
 const catalogue = showcaseGifts.filter(gift => !gifts.some(active => active.gift === gift.gift))
 gifts.push(...catalogue)
 const bearIndex=gifts.findIndex(prize=>prize.art==="standard_bear")
 if(bearIndex>0) gifts.unshift(...gifts.splice(bearIndex,1))
 useEffect(() => {
   const box = dayList.current
   const selected = box?.querySelector<HTMLElement>(".selected")
   if (!box || !selected) return
   const left = selected.getBoundingClientRect().left - box.getBoundingClientRect().left
   box.scrollBy({left: left + (selected.clientWidth - box.clientWidth) / 2})
 }, [day,u.streak])
 const demo=sectors.some(s=>s.kind==="demo")
 const clock=[Math.floor(left/3600),Math.floor(left/60)%60,left%60].map(x=>String(x).padStart(2,"0")).join(":")
 return <div className="gift-room reference-wheel">
 <div className="wheel-play">
 <div className="room-title"><h1>Крути колесо</h1><p>{giftWeight ? "И выигрывай подарки бесплатно" : "Доступны бесплатные прокруты"}</p></div>
 <div className="dial-field">
   <div className="wheel-tools"><button className="wheel-balance" onClick={()=>showInfo("balance")} aria-label={`Доступные прокруты: ${u.balance}`}><Ticket size={14}/> {u.balance}</button><div>
     <button onClick={()=>showInfo("chance")}>Шанс {chance}</button>
     <button onClick={()=>showInfo("friends")}>+{u.referral_reward} {u.referral_reward===1?"спин":"спина"}</button>
   </div></div>
   <PrizeDial {...{sectors,angle,spinning,reduced}} interactive={!busy} onSpin={canSpin ? roll : undefined}/>
 </div>
 </div>
 <div className="wheel-details">
 <div className="streak-line"><div className="line-heading"><h2>Серия</h2><small>{day===null?u.streak+" дн.":"День "+day+(day<=u.streak?" · пройден":" · впереди")}</small></div><div className="day-list" ref={dayList}>{days.map(d=><button className={(d<=u.streak?"collected ":"")+(d===(day??Math.max(1,u.streak))?"selected":"")} key={d} onClick={()=>choose(d)} aria-label={'День '+d}>{d<=u.streak?<Check size={11}/>:null}{d} день</button>)}</div></div>
 <div className="line-heading"><h2>Возможные призы</h2></div>
 <div className="prize-gallery">
   <GiftStrip>{gifts.map((s,i)=><button className={s.weight ? "gift-card" : "gift-card gift-unavailable"} key={i} aria-label={s.title} onClick={()=>select(i)}><Artwork prize={s}/></button>)}</GiftStrip>
 </div>
 {!giftWeight && <p className="wheel-trial">Подарки из галереи пока недоступны для выигрыша.</p>}
 <div className="daily-line"><Clock3 size={14}/>{u.balance ? <>Доступно прокрутов <strong>{u.balance}</strong></> : left ? <>До бесплатного прокрута <strong>{clock}</strong></> : <button disabled={busy} onClick={claim}>Забрать ежедневную попытку <span>+1</span></button>}</div>
 <div className="action-line">
  {canSpin || spinning
   ? <button className="free-spin" disabled={!canSpin} onClick={roll}><RotateCw size={17}/>{spinning?"Вращается…":recovering?"Проверить прокрут":"Крутить!"}</button>
   : u.paid_spin_price && tg?.openInvoice
     ? <button className="paid-spin" disabled={busy} onClick={buy}>Прокрут за {u.paid_spin_price} <Star size={16} fill="#ffbf4a" color="#ffbf4a"/></button>
     : null}
  {!u.balance && !spinning && <InviteFriend reference={u.ref}/>}
 </div>
 {demo&&<p className="wheel-trial">Пробные прокрутки без выдачи подарков</p>}
 </div>
 {info&&<WheelSheet label="Правила рулетки" close={()=>showInfo(null)}>
  <h2 className="sheet-figure">{info==="chance"?chance:info==="balance"?u.balance:`+${u.referral_reward}`}</h2>
  <strong>{info==="chance"?"Твой шанс на подарок":info==="balance"?"Доступно прокрутов":`Прокруты за каждых ${u.referral_target} друзей`}</strong>
  <p>{info==="chance"?"Текущий шанс по таблице рулетки. Шансы отдельных подарков можно посмотреть в галерее.":info==="balance"?"Ежедневная попытка доступна после окончания таймера.":`Подтверждено: ${u.friends}. В ожидании: ${u.friends_pending}. До бонуса осталось: ${u.referral_target-u.friends%u.referral_target}.`}</p>
  <InviteFriend reference={u.ref}/>
 </WheelSheet>}
 {pick!==null&&gifts[pick]&&<WheelSheet label="Карточка подарка" close={()=>select(null)}>
  <div className="showpiece"><Artwork prize={gifts[pick]} animated={!reduced}/></div>
  <h2 className="bears-result-title">{gifts[pick].title}</h2>
  <p>{gifts[pick].weight ? <>Вероятность выпадения · {odds(gifts[pick],sectors)}</> : "Пока недоступен для выигрыша"}</p>
  <button className="bears-primary" onClick={()=>select(null)}>К колесу</button>
 </WheelSheet>}
 </div>
}
