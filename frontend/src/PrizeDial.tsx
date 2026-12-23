import { useId, useRef, useState, type PointerEvent } from "react"
import rose from "./assets/gifts/standard_rose.webp"
import { Gift, Star, Ticket } from "lucide-react"
import { giftArt, wheelFaces } from "./giftArt"
import type { Sector } from "./api"

export function Artwork({prize, animated = false}: {prize: Sector; animated?: boolean}) {
  const image = giftArt(prize, animated)
  return image ? <img alt={prize.title} src={image}/> : prize.kind === "empty" ? <Star/> : prize.emoji ? <span aria-hidden="true">{prize.emoji}</span> : <Gift/>
}

function point(degrees: number, radius: number) {
  const radians = degrees * Math.PI / 180
  return [160 + radius * Math.sin(radians), 160 - radius * Math.cos(radians)]
}

export function PrizeDial({sectors, angle, spinning, reduced, interactive, idle, onSpin}: {sectors: Sector[], angle: number, spinning: boolean, reduced: boolean, interactive: boolean, idle?: boolean, onSpin?: () => void}) {
  const id = useId().replace(/:/g, "")
  const paint = (name: string) => `url(#${id}-${name})`
  const gesture = useRef<{id: number, previous: number, distance: number} | null>(null)
  const [drag, setDrag] = useState<number | null>(null)

  function pointerAngle(event: PointerEvent<SVGSVGElement>) {
    const {left, top, width, height} = event.currentTarget.getBoundingClientRect()
    return Math.atan2(event.clientY - top - height / 2, event.clientX - left - width / 2) * 180 / Math.PI
  }

  function beginDrag(event: PointerEvent<SVGSVGElement>) {
    if (!interactive || gesture.current || !event.isPrimary || event.button !== 0) return
    event.currentTarget.setPointerCapture(event.pointerId)
    gesture.current = {id: event.pointerId, previous: pointerAngle(event), distance: 0}
    setDrag(0)
  }

  function moveDrag(event: PointerEvent<SVGSVGElement>) {
    const current = gesture.current
    if (!current || current.id !== event.pointerId) return
    const next = pointerAngle(event)
    current.distance += (next - current.previous + 540) % 360 - 180
    current.previous = next
    setDrag(Math.max(-28, Math.min(28, current.distance * .4)))
  }

  function endDrag(event: PointerEvent<SVGSVGElement>, released: boolean) {
    const current = gesture.current
    if (!current || current.id !== event.pointerId) return
    gesture.current = null
    setDrag(null)
    if (released && Math.abs(current.distance) >= 18) onSpin?.()
  }

  const faces = wheelFaces(sectors)
  const isWide = faces.length <= 16

  const rotation = angle + (reduced ? 0 : drag ?? 0)
  const transition = reduced || drag !== null ? "none" : spinning ? "transform 3.28s cubic-bezier(.36,.03,.1,1)" : "transform .28s ease-out"
  const isIdle = idle && !reduced && !spinning && drag === null

  return <div className={"dial-stage" + (spinning ? " moving" : isIdle ? " idle" : "")}>
    <svg className="premium-halo" viewBox="0 0 320 320" aria-hidden="true">
      {Array.from({length:36},(_,i)=>{
        const angle = 23 + (i % 9) * 5.5 + 90 * Math.floor(i / 9)
        const [x,y] = point(angle,162 + (i * 13 % 21))
        return <g key={i} transform={`translate(${x} ${y}) rotate(${angle}) scale(${.35+(i*7%10)/12})`}>
          <path fill={i%3===0?"#9acaff":"#f2fcff"} style={{animationDelay:`-${(i*1.73)%3}s`}}
            d="M0 -5Q.5 -.5 4 0Q.5 .5 0 5Q-.5 .5 -4 0Q-.5 -.5 0 -5"/>
        </g>
      })}
    </svg>
    <svg className={"dial" + (interactive ? " draggable" : "") + (drag !== null ? " dragging" : "")}
      onPointerDown={beginDrag} onPointerMove={moveDrag}
      onPointerUp={event => endDrag(event, true)}
      onPointerCancel={event => endDrag(event, false)}
      onLostPointerCapture={event => endDrag(event, false)}
      viewBox="0 0 320 320" role="img" aria-label="Колесо подарков">
      <defs>
        <linearGradient id={id+"-rim"} x1="0" y1="0" x2=".35" y2="1">
          <stop stopColor="#f5fdff"/><stop offset=".23" stopColor="#69d6ff"/>
          <stop offset=".54" stopColor="#438bff"/><stop offset=".8" stopColor="#9479ff"/><stop offset="1" stopColor="#f1caff"/>
        </linearGradient>
        <linearGradient id={id+"-bezel"} x2=".85" y2="1">
          <stop stopColor="#93dfff"/><stop offset=".3" stopColor="#253e79"/><stop offset=".48" stopColor="#549bff"/>
          <stop offset=".72" stopColor="#292257"/><stop offset="1" stopColor="#b697ff"/>
        </linearGradient>
        <path id={id+"-spark"} d="M0 -5Q.5 -.5 4 0Q.5 .5 0 5Q-.5 .5 -4 0Q-.5 -.5 0 -5"/>
        {Object.entries({
          slice:["#243171","#3761ad","#32548e"], blank:["#10182e","#1a294c","#182442"],
          boost:["#6140b9","#ac6afb","#7949ee"], core:["#3869b5","#183163","#101c40"]
        }).map(([name,colors])=><radialGradient key={name} id={id+"-"+name} gradientUnits="userSpaceOnUse" cx="160" cy="160" r={name==="core"?46:145}>
          <stop stopColor={colors[0]}/><stop offset=".82" stopColor={colors[1]}/><stop offset="1" stopColor={colors[2]}/>
        </radialGradient>)}
      </defs>
      <circle cx="160" cy="160" r="155" fill={paint("bezel")} stroke={paint("rim")} strokeWidth="1.5"/>
      <circle cx="160" cy="160" r="152" fill="#101c40" stroke="#122045"/>
      <circle cx="160" cy="160" r="146" fill="#101932" stroke={paint("rim")} strokeWidth="1.4"/>
      {Array.from({length:48},(_,i)=>{
        const [cx,cy]=point(i*7.5,149)
        return <circle key={i} cx={cx} cy={cy} r={i%2?.7:1.35} fill={i%2?"#779add":"#def5ff"}/>
      })}
      <g data-wheel-rotor="" style={{transformOrigin:"160px 160px",transform:`rotate(${rotation}deg)`,transition}}>
        {faces.map(({sector,slot,start,end,mid}) => {
          const prize = sectors[sector]
          const empty = prize.kind === "empty"
          const image = giftArt(prize)
          const bonus=prize.art==="rose_crazy"
          const size=Math.min(isWide ? 44 : 32,224*Math.sin(Math.min(180,end-start)*Math.PI/360))
          const [x,y]=point(mid,114)
          return <g key={slot} data-sector={sector} data-mid={mid}>
            <title>{prize.title}</title>
            <path d={`M160 160 L${point(start,144)} A144 144 0 ${end-start>180?1:0} 1 ${point(end,144)} Z`}
              className={angle && Math.abs((mid + angle) % 360 - 90) < .01 ? "landed" : undefined}
              fill={paint(empty ? "blank" : bonus ? "boost" : "slice")} stroke="#101c39" strokeWidth="1.3"/>
            <g transform={`translate(${x} ${y})`}>
              <g style={empty?undefined:{transform:`rotate(${-rotation}deg)`,transition}}>
              {empty ? <use href={"#"+id+"-spark"} fill="#84a7df" transform="scale(.86)"/>
                : bonus ? <text fill="#fff" fontWeight="750" fontSize="14" textAnchor="middle" dominantBaseline="central">+{prize.amount ?? 3}</text>
                : prize.gift==="RoseNft" ? <text fill="#fff" fontSize="10" textAnchor="middle">NFT</text>
                : image ? <image href={image} x={-size/2} y={-size/2} width={size} height={size}/>
                : prize.emoji ? <text textAnchor="middle" dominantBaseline="central" fontSize={size * .8}>{prize.emoji}</text>
                : <svg x={-size/2} y={-size/2} width={size} height={size} viewBox="0 0 28 28" fill="none" stroke="#fbe0ff"><Ticket x="2" y="2" /></svg>}
              </g>
            </g>
          </g>
        })}
      </g>
      <circle className="orbit-light" cx="160" cy="160" r="154" fill="none" stroke="white" strokeWidth="2.6" strokeLinecap="round" strokeDasharray="46 438"/>
      <circle cx="160" cy="160" r="49" fill={paint("bezel")} stroke="#121935" strokeWidth="3"/>
      <circle cx="160" cy="160" r="45" fill={paint("core")} stroke={paint("rim")}/>
      <image className="rose-core" href={rose} x="124" y="124" width="72" height="72"/>
      <use href={"#"+id+"-spark"} fill="#fff" transform="translate(129 149)"/>
      <use href={"#"+id+"-spark"} fill="#c6f6ff" transform="translate(190 170) scale(.8)"/>
    </svg>
    <svg className="ink-pointer" viewBox="0 0 34 32" aria-hidden="true">
      <path d="M4 13Q0 16 4 19L18 27A12 12 0 1 0 18 5Z" fill="#fff" stroke="#caeaff"/>
      <circle cx="21" cy="16" r="8" fill="#528aff"/>
      <path d="M21 10Q22 15 26 16Q22 17 21 22Q20 17 16 16Q20 15 21 10" fill="white"/>
    </svg>
  </div>
}
