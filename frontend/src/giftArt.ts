import premium from "./assets/telegram-premium.svg"
import duck from "./assets/duck-still.webp"
import type {Sector} from "./api"
const catalog=[{"art": "standard_cup", "gift": "5168043875654172773"}, {"art": "standard_rose", "gift": "5168103777563050263"}, {"art": "standard_cake", "gift": "5170144170496491616"}, {"art": "standard_heart", "gift": "5170145012310081615"}, {"art": "standard_bear", "gift": "5170233102089322756"}, {"art": "standard_box", "gift": "5170250947678437525"}, {"art": "standard_bouquet", "gift": "5170314324215857265"}, {"art": "standard_diamond", "gift": "5170521118301225164"}, {"art": "standard_rocket", "gift": "5170564780938756245"}, {"art": "standard_ring", "gift": "5170690322832818290"}, {"art": "standard_champagne", "gift": "6028601630662853006"}]
const images=import.meta.glob<string>("./assets/gifts/*.webp",{eager:true,import:"default"})
const animations=import.meta.glob<string>("./assets/animations/*.webp",{eager:true,import:"default"})

export function giftArt(prize: Sector, animated = false) {
  if (prize.delivery === "premium" || prize.gift === "RosePremium3") return premium
  if (prize.kind === "petal") return images["./assets/gifts/rose_petal.webp"]
  if (prize.kind === "bonus") return images["./assets/gifts/rose_retry.webp"]
  const mystery = prize.art === "rose_mystery" || prize.gift === "RoseMystery"
  const key = mystery ? "standard_box" : prize.art ?? catalog.find(item => item.gift === prize.gift)?.art
  if (animated && key !== "standard_bear") {
    const name = prize.kind === "empty" ? "duck" : key?.replace(/^standard_/, "")
    const animation = animations["./assets/animations/" + name + ".webp"]
    if (animation) return animation
  }
  if (prize.kind === "empty") return duck
  return images["./assets/gifts/" + key + ".webp"]
}

// The extra faces are visual copies of server outcomes. Their area does not set the odds.
const faceOrder = [
  "rocket", "bear", "rose", "cake", "box", "diamond",
  "heart", "cup", "bouquet", "ring", "champagne", "bear",
].map(art => art && "standard_" + art)

export function wheelFaces(sectors: Sector[]) {
  const empty: number[] = []
  const prizes: number[] = []
  sectors.forEach((sector, index) => (sector.kind === "empty" ? empty : prizes).push(index))

  let indices = sectors.map((_, index) => index)
  if (empty.length > 0 && empty.length <= faceOrder.length && prizes.length > 0 && prizes.length <= faceOrder.length) {
    const remaining = new Set(prizes)
    const ordered = faceOrder.map(art => {
      const index = prizes.find(i => remaining.has(i) && sectors[i].art === art)
      if (index !== undefined) remaining.delete(index)
      return index
    })
    const extras = [...remaining]
    indices = ordered.flatMap((index, slot) => [
      index ?? extras.shift() ?? prizes.find(i => sectors[i].art === faceOrder[slot]) ?? empty[slot % empty.length],
      empty[slot % empty.length],
    ])
  }

  const step = 360 / indices.length
  return indices.map((sector, slot) => ({
    sector,
    slot,
    start: slot * step,
    end: (slot + 1) * step,
    mid: (slot + .5) * step,
  }))
}

export function prizeKey(prize: Sector) {
  return JSON.stringify([prize.kind, prize.gift ?? prize.art ?? prize.title, prize.price])
}

const chanceFormat = new Intl.NumberFormat("ru-RU", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
})

export function formatChance(weight: number, total: number) {
  return chanceFormat.format(total ? 100 * weight / total : 0) + "%"
}

export function odds(prize: Sector, sectors: Sector[]) {
  const key = prizeKey(prize)
  const total = sectors.reduce((sum, sector) => sum + sector.weight, 0)
  const weight = sectors.reduce((sum, sector) => sum + (prizeKey(sector) === key ? sector.weight : 0), 0)
  return formatChance(weight, total)
}

export const showcaseGifts: Sector[] = [
  {kind: "gift", gift: "5170233102089322756", title: "Мишка", price: 15, weight: 0},
  {kind: "gift", gift: "5170145012310081615", title: "Сердце", price: 15, weight: 0},
  {kind: "gift", gift: "5170250947678437525", title: "Подарок", price: 25, weight: 0},
  {kind: "gift", gift: "5168103777563050263", title: "Роза", price: 25, weight: 0},
  {kind: "gift", gift: "5170144170496491616", title: "Торт", price: 50, weight: 0},
  {kind: "gift", gift: "5170314324215857265", title: "Букет", price: 50, weight: 0},
  {kind: "gift", gift: "6028601630662853006", title: "Шампанское", price: 50, weight: 0},
  {kind: "gift", gift: "5168043875654172773", title: "Кубок", price: 100, weight: 0},
  {kind: "gift", gift: "5170690322832818290", title: "Кольцо", price: 100, weight: 0},
  {kind: "gift", gift: "5170521118301225164", title: "Алмаз", price: 100, weight: 0},
  {kind: "gift", gift: "RosePremium3", title: "Telegram Premium", price: 1000, weight: 0},
  {kind: "gift", gift: "RoseMystery", title: "Таинственный приз", art: "rose_mystery", weight: 0},
]
