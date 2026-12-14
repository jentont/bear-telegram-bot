import { useId, useRef, useState, type PointerEvent } from "react"
import duck from "./assets/utya-hey-still.webp"
import waving from "./assets/utya-hey.webp"
import premium from "./assets/telegram-premium.svg"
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
        <linearGradient id={id+"-rim"} x1="0" y1="0" x2=".35" y2="1">
          <stop stopColor="#9be5ff"/><stop offset=".4" stopColor="#3284ec"/><stop offset="1" stopColor="#244576"/>
        </linearGradient>
        <radialGradient id={id+"-slice"} gradientUnits="userSpaceOnUse" cx="160" cy="160" r="146">
          <stop stopColor="#152746"/><stop offset="1" stopColor="#294f7b"/>
        </radialGradient>
        <linearGradient id={id+"-gold"} x2=".3" y2="1">
          <stop stopColor="#fff9a5"/><stop offset=".55" stopColor="#ffce38"/><stop offset="1" stopColor="#ff9023"/>
        </linearGradient>
        <path id={id+"-star"} d="M-2-8Q0-12 2-8L4-4 9-3Q12-2 9 1L6 4 7 9Q7 11 4 10L0 8-5 10Q-8 11-7 7L-6 4-10 0Q-12-3-8-3L-4-4Z"/>
      </defs>
      <circle cx="160" cy="160" r="154" fill="#132841" stroke={paint("rim")} strokeWidth="2"/>
      <circle cx="160" cy="160" r="148" fill="#111e31" stroke="#091624" strokeWidth="3"/>
      {faces.map(({slot,mid})=>{
        const [cx,cy]=point(mid,151.5)
        return <circle key={slot} cx={cx} cy={cy} r="1" fill="#9ad4ff"/>
      })}
      <g data-wheel-rotor="" style={{transformOrigin:"160px 160px", transform:`rotate(${angle + (reduced ? 0 : drag ?? 0)}deg)`, transition: reduced || drag !== null ? "none" : spinning ? "transform 3.65s cubic-bezier(.46,.02,.12,1)" : "transform .28s ease-out"}}>
        {faces.map(({sector,slot,start,end,mid}) => {
          const prize = sectors[sector]
          const empty = prize.kind === "empty"
          const image = giftArt(prize)
          const bonus=prize.art==="rose_crazy"
          const size=Math.min(isWide ? 44 : 32,224*Math.sin(Math.min(180,end-start)*Math.PI/360))
          const [x,y]=point(mid,115)
          return <g key={slot} data-sector={sector} data-mid={mid}>
            <title>{prize.title}</title>
            <path d={`M160 160 L${point(start,146)} A146 146 0 ${end-start>180?1:0} 1 ${point(end,146)} Z`}
              fill={empty ? "#17283f" : bonus ? "#215f9d" : paint("slice")} stroke="#102036" strokeWidth="1"/>
            <g transform={`translate(${x} ${y})`}>
              {empty ? <circle r="2.6" fill="#486486"/>
                : bonus ? <text fill="#fff" fontWeight="750" fontSize="14" textAnchor="middle" dominantBaseline="central">+{prize.amount ?? 3}</text>
                : prize.gift==="RoseNft" ? <text fill="#fff" fontSize="10" textAnchor="middle">NFT</text>
                : image ? <image href={image} x={-size/2} y={-size/2} width={size} height={size}/>
                : prize.emoji ? <text textAnchor="middle" dominantBaseline="central" fontSize={size * .8}>{prize.emoji}</text>
                : <svg x={-size/2} y={-size/2} width={size} height={size} viewBox="0 0 28 28" fill="none" stroke="#fbe0ff"><Ticket x="2" y="2" /></svg>}
            </g>
          </g>
        })}
      </g>
      <g className="duck-core">
        <circle cx="160" cy="160" r="49" fill="#0c192e" stroke="#365c80" strokeWidth="1"/>
        <image href={reduced || spinning ? duck : waving} x="126" y="126" width="68" height="68"/>
        <image href={premium} x="121" y="134" width="17" height="17" transform="rotate(-18 129 142)"/>
        <use href={"#"+id+"-star"} fill={paint("gold")} transform="translate(190 174) rotate(16) scale(.84)"/>
        <use href={"#"+id+"-star"} fill={paint("gold")} transform="translate(186 136) rotate(12) scale(.43)"/>
      </g>
    </svg>
    <svg className="ink-pointer" viewBox="0 0 34 32" aria-hidden="true">
      <path d="M4 13Q0 16 4 19L25 29Q31 32 31 25V7Q31 0 25 3Z" fill="#46b4ff" stroke="#d3f0ff" strokeWidth="2"/>
    </svg>
  </div>
}
