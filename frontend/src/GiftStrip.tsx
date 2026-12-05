import { useRef, type PointerEvent, type ReactNode } from "react"

export function GiftStrip({children}: {children: ReactNode}) {
  const gesture = useRef<{id: number, x: number, start: number, moved: boolean} | null>(null)
  const suppressClick = useRef(false)

  function start(event: PointerEvent<HTMLDivElement>) {
    suppressClick.current = false
    if (event.pointerType !== "mouse" || event.button !== 0) return
    gesture.current = {id: event.pointerId, x: event.clientX, start: event.currentTarget.scrollLeft, moved: false}
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const drag = gesture.current
    if (!drag || drag.id !== event.pointerId) return
    const distance = event.clientX - drag.x
    if (!drag.moved && Math.abs(distance) < 6) return
    const strip = event.currentTarget
    if (!drag.moved) {
      strip.setPointerCapture(event.pointerId)
      strip.classList.add("strip-dragging")
      suppressClick.current = true
      drag.moved = true
    }
    strip.scrollLeft = drag.start - distance
  }

  function end(event: PointerEvent<HTMLDivElement>) {
    const drag = gesture.current
    if (!drag || drag.id !== event.pointerId) return
    gesture.current = null
    const strip = event.currentTarget
    strip.classList.remove("strip-dragging")
    if (drag.moved && event.type === "pointerup" && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const distance = drag.x - event.clientX
      strip.scrollBy({left: Math.max(-90,Math.min(90,distance * .25)), behavior:"smooth"})
    }
  }

  return <div className="gift-strip" tabIndex={0} aria-label="Галерея подарков" onPointerDown={start} onPointerMove={move}
    onDragStart={event=>event.preventDefault()}
    onPointerUp={end} onPointerCancel={end} onLostPointerCapture={end}
    onPointerLeave={event=>{if (!gesture.current?.moved) end(event)}}
    onClickCapture={event=>{if (suppressClick.current && event.detail) {event.preventDefault();event.stopPropagation()}}}>
    {children}
  </div>
}
