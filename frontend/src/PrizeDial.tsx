import { useId, useRef, useState, type PointerEvent } from "react"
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

  const isIdle = idle && !reduced && !spinning && drag === null

  return <div className={"dial-stage" + (spinning ? " moving" : isIdle ? " idle" : "")}>
    <svg className={"dial" + (interactive ? " draggable" : "") + (drag !== null ? " dragging" : "")}
      onPointerDown={beginDrag} onPointerMove={moveDrag}
      onPointerUp={event => endDrag(event, true)}
      onPointerCancel={event => endDrag(event, false)}
      onLostPointerCapture={event => endDrag(event, false)}
      viewBox="0 0 320 320" role="img" aria-label="Колесо подарков">
      <defs>
        <radialGradient id={id+"-gift"}>
          <stop stopColor="#234776"/><stop offset="1" stopColor="#2e638f"/>
        </radialGradient>
        <linearGradient id={id+"-blue"} x2="0%" y2="100%">
          <stop stopColor="#5ac7ff"/><stop offset="1" stopColor="#1888d6"/>
        </linearGradient>
      </defs>
      <circle cx="160" cy="160" r="150" fill="#172b40" stroke="#5287ad" strokeWidth="1"/>
      <circle cx="160" cy="160" r="145" fill="#254460" stroke="#70c8ff" strokeWidth="2"/>
      <g data-wheel-rotor="" style={{transformOrigin:"160px 160px", transform:`rotate(${angle + (reduced ? 0 : drag ?? 0)}deg)`, transition: reduced || drag !== null ? "none" : spinning ? "transform 3.65s cubic-bezier(.46,.02,.12,1)" : "transform .28s ease-out"}}>
        {faces.map(({sector,slot,start,end,mid}) => {
          const prize = sectors[sector]
          const empty = prize.kind === "empty"
          const image = giftArt(prize)
          const label = prize.art === "rose_crazy" ? "✦ Crazy Wheel"
            : prize.gift === "RosePremium3" || prize.delivery === "premium" ? "★ Premium"
            : prize.gift === "RoseNft" ? "NFT" : null
          const size = Math.min(isWide ? 43 : 30, 202 * Math.sin(Math.min(180,end-start)*Math.PI/360))
          const [x,y] = point(mid, label ? 99 : 114)
          const rotation = label ? (mid > 180 ? mid + 90 : mid - 90) : mid
          return <g key={slot} data-sector={sector} data-mid={mid}>
            <title>{prize.title}</title>
            <path d={`M160 160 L${point(start,143)} A143 143 0 ${end-start>180?1:0} 1 ${point(end,143)} Z`}
              stroke="#152e48" strokeWidth=".85" fill={label ? paint("blue") : empty ? "#203c59" : paint("gift")}/>
            <g transform={`translate(${x} ${y}) rotate(${rotation})`}>
              {empty ? <g opacity=".46"><Plane size={Math.min(size*.6,16)}/></g>
                : label ? <text fill="white" fontSize="9" fontWeight="800" textLength={label==="NFT"?22:64} lengthAdjust="spacingAndGlyphs" textAnchor="middle" dominantBaseline="central">{label}</text>
                : image ? <image href={image} x={-size/2} y={-size/2} width={size} height={size}/>
                : prize.emoji ? <text textAnchor="middle" dominantBaseline="central" fontSize={size * .8}>{prize.emoji}</text>
                : <svg x={-size/2} y={-size/2} width={size} height={size} viewBox="0 0 28 28" fill="none" stroke="#fbe0ff"><Ticket x="2" y="2" /></svg>}
            </g>
          </g>
        })}
      </g>
      <g className="wheel-hub">
        <circle cx="160" cy="160" r="31" fill={paint("blue")} stroke="#172d46" strokeWidth="4"/>
        <g transform="translate(159 160)"><Plane size={34}/></g>
      </g>
    </svg>
    <svg className="ink-pointer" viewBox="0 0 36 32" aria-hidden="true">
      <path d="M4 13Q0 16 4 19L25 29Q32 32 32 24V8Q32 0 25 3Z" fill="#62c6ff" stroke="white" strokeWidth="2"/>
    </svg>
  </div>
}

export function Plane({size}: {size:number}) {
  return <svg x={-size/2} y={-size/2} width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#afdeff" d="M15 28L19 42 31 31 43 7Z"/>
    <path fill="#fff" d="M4 22 42 6Q47 4 45 11L38 40Q37 45 32 42L20 33 36 15Q37 13 34 15L15 28 4 25Q0 24 4 22"/>
    <path fill="#6ab6e8" d="M19 42 20 33 26 37Z"/>
  </svg>
}
