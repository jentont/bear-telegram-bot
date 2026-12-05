import { useState } from "react";
import { WheelSheet } from "./WheelSheet";
import diamond from "./assets/gifts/standard_diamond.webp";
import petal from "./assets/gifts/rose_petal.webp";
import box from "./assets/gifts/standard_box.webp";

const seenKey = "rose-spin:tour-seen";
const languageKey = "rose-spin:tour-language";
const art = [diamond, petal, box];

export function hasSeenTour() {
  return localStorage.getItem(seenKey) === "1";
}

export function WheelTour({close, petalTarget}: {close: () => void; petalTarget: number}) {
  const [language, setLanguage] = useState(localStorage.getItem(languageKey) === "en" ? "en" : "ru");
  const [step, setStep] = useState(0);
  const en = language === "en";
  const title = en ? "How to play" : "Как играть";
  const steps = en ? [
    {label: "Spin", title: "Spin the wheel", text: "Claim your daily reward, then tap Spin."},
    {label: "Petals", title: "Collect rose petals", text: `Collect ${petalTarget} petals to claim a guaranteed rose. Tap the petal counter to check your progress.`},
    {label: "Gifts", title: "Claim your prize", text: "When a gift drops, choose how to claim it. Eligible gifts can be exchanged for extra spins."},
  ] : [
    {label: "Прокрут", title: "Крути колесо", text: "Забери ежедневную награду и нажми «Крутить!»"},
    {label: "Лепестки", title: "Собирай лепестки", text: `За ${petalTarget} лепестков ты гарантированно получишь розу. Нажми на счётчик лепестков, чтобы посмотреть прогресс.`},
    {label: "Призы", title: "Забирай призы", text: "Когда выпадет подарок, выбери способ получения. Некоторые подарки можно обменять на прокруты."},
  ];
  const current = steps[step];
  const last = step === steps.length - 1;

  function finish() {
    localStorage.setItem(seenKey, "1");
    close();
  }

  return <WheelSheet label={title} close={finish} className="tour-sheet">
    <div lang={language}>
      <div className="tour-heading">
        <strong>{title}</strong>
        <select aria-label={en ? "Tour language" : "Язык обучения"} value={language} onChange={event => {
          const next = event.target.value;
          localStorage.setItem(languageKey, next);
          setLanguage(next);
        }}>
          <option value="ru" lang="ru">Русский</option>
          <option value="en" lang="en">English</option>
        </select>
      </div>
      <nav className="tour-steps" aria-label={en ? "Tour steps" : "Шаги обучения"}>
        {steps.map((item, index) => <button key={index} aria-current={index === step ? "step" : undefined}
          onClick={() => setStep(index)}>{item.label}</button>)}
      </nav>
      <div className="tour-stage" aria-hidden="true"><img src={art[step]} alt=""/></div>
      <div aria-live="polite">
        <h2>{current.title}</h2>
        <p>{current.text}</p>
      </div>
      <div className="tour-actions">
        <button className="bears-secondary" onClick={step ? () => setStep(step - 1) : finish}>
          {step ? (en ? "Back" : "Назад") : (en ? "Skip" : "Пропустить")}
        </button>
        <button className="bears-primary" onClick={last ? finish : () => setStep(step + 1)}>
          {last ? (en ? "Play" : "К колесу") : (en ? "Next" : "Дальше")}
        </button>
      </div>
    </div>
  </WheelSheet>;
}
