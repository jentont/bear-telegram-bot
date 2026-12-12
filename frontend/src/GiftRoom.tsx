import {InviteFriend, WheelSheet} from "./WheelSheet"
import {GiftStrip} from "./GiftStrip"
import {useEffect,useRef,useState} from "react"
import {Ticket,RotateCw,Star,Menu,UsersRound,ChartNoAxesColumn} from "lucide-react"
import type {WheelProfile as Profile, Sector} from "./api"
import {PrizeDial,Artwork} from "./PrizeDial"
import {formatChance,odds,prizeKey,showcaseGifts} from "./giftArt"
import petalArt from "./assets/gifts/rose_petal.webp"

export function GiftRoom({u,sectors,angle,busy,reduced,spinning,recovering,left,streakExpired,roll,claim,buy,exchangePending,redeem}:{u:Profile;sectors:Sector[];angle:number;busy:boolean;reduced:boolean;spinning:boolean;recovering:boolean;left:number;streakExpired:boolean;roll:()=>void;claim:()=>void;buy:()=>void;exchangePending:boolean;redeem:()=>void}){
 const canSpin = !busy && (u.balance > 0 || recovering)
 const showPaidOffer = u.balance === 0 && left > 0 && !recovering && !spinning && u.paid_spin_price != null
 const [pick,select]=useState<string|null>(null)
 const [info,showInfo]=useState<"menu"|"chance"|"friends"|"petals"|null>(null)
 const dayList=useRef<HTMLDivElement>(null)
 const total=sectors.reduce((sum,s)=>sum+s.weight,0)
 const giftWeight=sectors.reduce((sum,s)=>sum+((s.kind==="gift"||s.kind==="demo")?s.weight:0),0)
 const chance=formatChance(giftWeight,total)
 const activeGifts = [...new Map(sectors.filter(s=>["gift","demo"].includes(s.kind) && s.gift!=="RoseNft")
   .map(s=>[prizeKey(s),s])).values()]
 const gifts = [
   ...showcaseGifts.map(gift => activeGifts.find(active => active.gift === gift.gift) ?? gift),
   ...activeGifts.filter(active => !showcaseGifts.some(gift => gift.gift === active.gift)),
 ].sort((a,b) => (a.price ?? Infinity) - (b.price ?? Infinity))
 const pickedGift = gifts.find(gift => prizeKey(gift) === pick)
 const demo=sectors.some(s=>s.kind==="demo")
 const schedule = u.daily_rewards?.length ? u.daily_rewards : [1]
 const streak = streakExpired ? 0 : u.streak
 const dailyReward = schedule[streak % schedule.length]
 const petals = u.petals ?? 0
 const petalTarget = u.petal_target ?? 25
 const activeDay = streak ? (streak - 1) % 21 + 1 : 0
 useEffect(()=>{
   const strip = dayList.current
   const selected = strip?.querySelector<HTMLElement>(".selected")
   if (strip && selected) strip.scrollLeft = selected.offsetLeft + selected.offsetWidth > strip.clientWidth ? selected.offsetLeft - strip.clientWidth / 3 : 0
 }, [activeDay,info])
 return <div className="gift-room reference-wheel">
 <div className="wheel-play">
 <div className="spin-header">
   <span><Ticket size={18}/> Прокруты · {u.balance}</span>
   <button onClick={()=>showInfo("menu")}><Menu size={18}/>Меню</button>
 </div>
 <div className="dial-field">
   <PrizeDial {...{sectors,angle,spinning,reduced}} interactive={!busy} idle={!busy && !recovering && angle === 0 && pick === null && info === null} onSpin={canSpin ? roll : undefined}/>
 </div>
 </div>
 <div className="wheel-details">
 <div className={showPaidOffer ? "action-line paid-offer" : "action-line"}>
  {(u.balance > 0 || recovering || spinning) &&
    <button className="free-spin" aria-busy={spinning || undefined} disabled={!canSpin} onClick={roll}><RotateCw size={17} aria-hidden="true"/>{spinning?"Вращается…":recovering?"Проверить прокрут":"Крутить колесо"}{u.next_spin_boosted && !spinning && !recovering && <span className="spin-boost-badge">шанс ×2</span>}</button>}
  {left === 0 && <button className={u.balance || recovering || spinning ? "daily-claim" : "daily-claim daily-claim-primary"} disabled={busy} onClick={claim}>
    <Ticket size={14} aria-hidden="true"/> Забрать ежедневную награду <span>+{dailyReward}</span>
  </button>}
  {showPaidOffer && <>
    <p className="paid-offer-note">Бесплатные прокруты закончились</p>
    <button className="paid-spin" disabled={busy} onClick={buy}
      aria-label={`Крутить за ${u.paid_spin_price} звёзд, шанс на подарок ×2`}>
      Крутить за {u.paid_spin_price} <Star size={17} fill="#ffbf4a" color="#ffbf4a" aria-hidden="true"/>
      <span className="spin-boost-badge">шанс ×2</span>
    </button>
  </>}
  <InviteFriend reference={u.ref}/>
  {!giftWeight && <p className="wheel-trial">Подарки пока недоступны для выигрыша</p>}
 </div>
 {demo&&<p className="wheel-trial">Пробные прокрутки без выдачи подарков</p>}
 </div>
 {info==="menu"&&<WheelSheet label="Меню" className="menu-sheet" close={()=>showInfo(null)}>
 <div role="group" className="spin-menu" aria-label="Меню колеса">
   <button onClick={()=>showInfo("petals")}><img src={petalArt} alt=""/> {petals}/{petalTarget}<small>Лепестки</small></button>
   <button onClick={()=>showInfo("chance")}><ChartNoAxesColumn size={17}/>{chance}<small>Шанс на приз</small></button>
   <button onClick={()=>showInfo("friends")}><UsersRound size={17}/>{u.friends}<small>Друзья</small></button>
 </div>
 <div className="streak-line">
   <div className="line-heading"><h2>Серия дней</h2></div>
   <div className="day-list" ref={dayList} tabIndex={0} aria-label="Дни серии">
     {Array.from({length:21},(_,index)=>{
       const day=index+1
       const reward=schedule[(streak-activeDay+index) % schedule.length]
       return <span key={day} className={day===activeDay ? "selected" : undefined} aria-current={day===activeDay ? "step" : undefined}>
         {day} день{reward>1 && <small>+{reward} <Ticket size={11} aria-hidden="true"/></small>}
       </span>
     })}
   </div>
 </div>
 <div className="prize-gallery" role="region" aria-labelledby="prize-strip-title">
   <div className="line-heading"><h2 id="prize-strip-title">Подарки</h2></div>
   <GiftStrip>
     {gifts.map(gift => (
       <button className="gift-card" key={prizeKey(gift)} aria-label={gift.title} title={gift.title} onClick={() => {showInfo(null);select(prizeKey(gift))}}>
         <span className="gift-layer" aria-hidden="true">
           {gift.gift === "RosePremium3" ? (
             <span className="gift-tile gift-tile-premium"><Star fill="currentColor" strokeLinejoin="round"/></span>
           ) : gift.gift === "RoseMystery" ? (
             <span className="gift-tile gift-tile-mystery">?</span>
           ) : (
             <Artwork prize={gift}/>
           )}
         </span>
       </button>
     ))}
   </GiftStrip>

 </div>
 </WheelSheet>}
 {info==="petals"&&<WheelSheet label="Лепестки розы" close={()=>showInfo(null)} className="petal-sheet">
  <div className="petal-stage" aria-hidden="true"><img src={petalArt} alt=""/></div>
  <h2>Лепестки розы</h2>
  <div className="petal-progress">
   <strong aria-label={`Собрано ${petals} из ${petalTarget} лепестков`}>{petals}<span> / {petalTarget}</span></strong>
   <progress aria-label="Прогресс до розы" value={Math.min(petals, petalTarget)} max={petalTarget}/>
  </div>
  <p>Лови лепестки на колесе. За {petalTarget} лепестков ты гарантированно получишь розу.</p>
  {(exchangePending || petals>=petalTarget) && <button className="bears-primary" disabled={busy} onClick={()=>{showInfo(null);redeem()}}>
    {exchangePending ? "Проверить обмен" : "Обменять на розу"}
  </button>}
 </WheelSheet>}
 {info&&info!=="menu"&&info!=="petals"&&<WheelSheet label="Правила рулетки" close={()=>showInfo(null)}>
  <h2 className="sheet-figure">{info==="chance"?chance:`+${u.referral_reward}`}</h2>
  <strong>{info==="chance"?"Твой шанс на подарок":`Прокруты за каждых ${u.referral_target} друзей`}</strong>
  <p>{info==="chance"?"Текущий шанс по таблице рулетки. Шансы отдельных подарков можно посмотреть в галерее.":`Подтверждено: ${u.friends}. В ожидании: ${u.friends_pending}. До бонуса осталось: ${u.referral_target-u.friends%u.referral_target}.`}</p>
  <InviteFriend reference={u.ref}/>
 </WheelSheet>}
 {pickedGift&&<WheelSheet label="Карточка подарка" close={()=>select(null)}>
  <div className="showpiece"><Artwork prize={pickedGift} animated={!reduced}/></div>
  <h2 className="bears-result-title">{pickedGift.title}</h2>
  <p>{pickedGift.weight ? <>Вероятность выпадения · {odds(pickedGift,sectors)}</> : "Пока недоступен для выигрыша"}</p>
  <button className="bears-primary" onClick={()=>select(null)}>К колесу</button>
 </WheelSheet>}
 </div>
}
