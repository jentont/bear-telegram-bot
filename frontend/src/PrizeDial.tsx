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
    <svg className="wheel-sparkles" viewBox="0 0 370 370" aria-hidden="true">
      {[[35,63,3],[85,24,1.9],[143,12,2],[218,20,2.6],[265,15,4],[308,38,2.6],[338,72,3.4],[359,113,2.1],[356,149,4.6],[345,235,1.6],[349,277,3.5],[329,312,2],[291,337,3],[271,348,2.3],[221,354,3.7],[186,364,2],[123,357,2.9],[93,336,4.8],[48,317,5.1],[29,283,2.3],[17,252,3.8],[9,206,1.9],[17,136,2.5],[24,116,1.5],[40,97,3.1]].map(([x,y,r],i)=>
        <path key={i} className={i%3===0 ? "bright" : undefined} transform={`translate(${x} ${y}) rotate(${i%2 ? 22 : -18}) scale(${r})`} d="M0-1 .22-.23 1 0 .22.23 0 1-.22.23-1 0-.22-.23Z"/>
      )}
    </svg>
    <svg className={"dial" + (interactive ? " draggable" : "") + (drag !== null ? " dragging" : "")}
      onPointerDown={beginDrag} onPointerMove={moveDrag}
      onPointerUp={event => endDrag(event, true)}
      onPointerCancel={event => endDrag(event, false)}
      onLostPointerCapture={event => endDrag(event, false)}
      viewBox="0 0 320 320" role="img" aria-label="Колесо подарков">
      <defs>
        <linearGradient id={id+"-pearl"} x1="5%" y1="77%" x2="94%" y2="15%">
          <stop stopColor="#afa5ff"/><stop offset=".27" stopColor="#e3e1ff"/>
          <stop offset=".53" stopColor="#d9c9f8"/><stop offset=".78" stopColor="#ecc8ff"/>
          <stop offset="1" stopColor="#fbe0ff"/>
        </linearGradient>
        <radialGradient id={id+"-bevel"}>
          <stop offset=".815" stopColor="#101013" stopOpacity=".56"/>
          <stop offset=".875" stopColor="#8b8b92" stopOpacity=".18"/>
          <stop offset=".932" stopColor="#ffffff" stopOpacity=".7"/>
          <stop offset=".981" stopColor="#fffffe" stopOpacity=".21"/>
          <stop offset="1" stopColor="#595a60" stopOpacity=".32"/>
        </radialGradient>
        <radialGradient id={id+"-steel"}>
          <stop stopColor="#fffafa"/><stop offset=".65" stopColor="#f4f1e7"/><stop offset="1" stopColor="#f1e5f0"/>
        </radialGradient>
        <radialGradient id={id+"-graphite"}>
          <stop stopColor="#f7f4fd"/><stop offset=".65" stopColor="#e7e1f1"/><stop offset="1" stopColor="#e0dbef"/>
        </radialGradient>
        <radialGradient id={id+"-shadow"}>
          <stop offset=".74" stopColor="#111114" stopOpacity="0"/>
          <stop offset="1" stopColor="#5a4f64" stopOpacity=".13"/>
        </radialGradient>
        <radialGradient id={id+"-hub"} cx="36%" cy="24%" r="82%">
          <stop stopColor="#e6c6ff"/><stop offset=".53" stopColor="#a779ec"/>
          <stop offset="1" stopColor="#7149ca"/>
        </radialGradient>
        <linearGradient id={id+"-shine"} x2="35%" y2="100%">
          <stop stopColor="#ffffff" stopOpacity=".94"/>
          <stop offset=".5" stopColor="#ffffff" stopOpacity=".5"/>
          <stop offset="1" stopColor="#ffffff" stopOpacity="0"/>
        </linearGradient>
        <linearGradient id={id+"-rose"} x1="40%" y1="98%" x2="90%" y2="20%">
          <stop stopColor="#8c52e6"/><stop offset=".6" stopColor="#d452d8"/><stop offset="1" stopColor="#fca4a7"/>
        </linearGradient>
        <linearGradient id={id+"-ice"} x1="70%" y1="25%" x2="80%" y2="100%">
          <stop stopColor="#9076e6"/><stop offset=".66" stopColor="#bba7f2"/><stop offset="1" stopColor="#e3c2f7"/>
        </linearGradient>
        <linearGradient id={id+"-blue"} x1="80%" y1="20%" x2="0%" y2="95%">
          <stop stopColor="#7c75f5"/><stop offset=".56" stopColor="#9b93ff"/><stop offset="1" stopColor="#b7e9f4"/>
        </linearGradient>
      </defs>
      <circle cx="160" cy="160" r="156" fill={paint("pearl")} stroke="#b8bdc7" strokeWidth=".8"/>
      <circle cx="160" cy="160" r="155.5" fill={paint("bevel")}/>
      <path className="wheel-rim-shine" d="M15 148A146 146 0 0 1 282 79" fill="none" stroke={paint("shine")} strokeWidth="4" strokeLinecap="round"/>
      <circle className="rim-motion" cx="160" cy="160" r="149" fill="none" stroke="#fffffe" strokeWidth="3" strokeDasharray="105 831" strokeLinecap="round"/>
      <circle cx="160" cy="160" r="134.5" fill="#25252a" stroke="#9d9fa7" strokeWidth="1.4"/>
      <g data-wheel-rotor="" style={{transformOrigin:"160px 160px", transform:`rotate(${angle + (reduced ? 0 : drag ?? 0)}deg)`, transition: reduced || drag !== null ? "none" : spinning ? "transform 3.65s cubic-bezier(.46,.02,.12,1)" : "transform .28s ease-out"}}>
        {faces.map(({sector,slot,start,end,mid}) => {
          const prize = sectors[sector]
          const empty = prize.kind === "empty"
          const image = giftArt(prize)
          const label = prize.art === "rose_crazy" ? "✦ Crazy Wheel"
            : prize.gift === "RosePremium3" || prize.delivery === "premium" ? "★ Premium"
            : prize.gift === "RoseNft" ? "NFT" : null
          const accent = prize.art === "rose_crazy" ? "rose" : label === "NFT" ? "blue" : label ? "ice" : undefined
          const size = Math.min(isWide ? 43 : 28, 199 * Math.sin(Math.min(180,end-start)*Math.PI/360))
          const [x,y] = point(mid, label ? 92 : 107)
          const rotation = mid > 180 ? mid + 90 : mid - 90
          return <g key={slot} data-sector={sector} data-mid={mid}>
            <title>{prize.title}</title>
            <path d={`M160 160 L${point(start,133)} A133 133 0 ${end-start>180?1:0} 1 ${point(end,133)} Z`}
              stroke="#ada2ce" strokeOpacity=".4" strokeWidth=".75" fill={paint(accent ?? (empty || isWide && slot%2 ? "graphite" : "steel"))}/>
            <g transform={`translate(${x} ${y}) rotate(${rotation})`}>
              {empty ? <text className="wheel-empty" textAnchor="middle" dominantBaseline="central">Пусто!</text>
                : label ? <text className={`wheel-accent wheel-accent-${accent}`} textLength={label === "NFT" ? 22 : 61} lengthAdjust="spacingAndGlyphs" textAnchor="middle" dominantBaseline="central">{label}</text>
                : image ? <image href={image} x={-size/2} y={-size/2} width={size} height={size}/>
                : prize.emoji ? <text textAnchor="middle" dominantBaseline="central" fontSize={size * .8}>{prize.emoji}</text>
                : <svg x={-size/2} y={-size/2} width={size} height={size} viewBox="0 0 28 28" fill="none" stroke="#fbe0ff"><Ticket x="2" y="2" /></svg>}
            </g>
          </g>
        })}
      </g>
      <circle cx="160" cy="160" r="133" fill={paint("shadow")}/>
      <g className="wheel-hub">
        <circle cx="160" cy="160" r="23.6" fill="#301719" opacity=".24"/>
        <circle cx="160" cy="160" r="23" fill={paint("pearl")} stroke="#dedfe2" strokeWidth="1.2"/>
        <circle cx="160" cy="160" r="18.7" fill={paint("hub")} stroke="#a76d76" strokeWidth="1"/>
        <Star x="149" y="149" width="22" height="22" color="#fff" fill="#fff"/>
      </g>
    </svg>
    <svg className="ink-pointer" viewBox="0 0 54 29" aria-hidden="true">
      <path d="M3 14.5 35 3q16-4 17 11.5Q51 30 35 26Z" fill={paint("pearl")} stroke="#f1e8eb" strokeWidth="1.3"/>
      <path d="M4 14.5 33 12l-4 11Z" fill="#8b8992"/>
      <circle cx="39" cy="14.5" r="10" fill={paint("hub")} stroke="#da9ca8" strokeWidth="1.3"/>
      <Star x="34" y="9.5" width="10" height="10" color="#fff" fill="#fff"/>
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
