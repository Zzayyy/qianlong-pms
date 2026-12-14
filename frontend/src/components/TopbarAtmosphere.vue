<script setup lang="ts">
/**
 * 顶栏氛围层：星尘 / 雪花 / 细雨，纯 CSS 动画 + transform/opacity。
 * 刻意不用定时器或逐帧计算：粒子只在挂载时随机生成一次，之后交给合成层跑，
 * 组件卸载时 DOM 一起销毁，动画随之停止，无额外资源需要手动清理。
 */
import { computed, ref, watch } from 'vue'

type AtmosphereTheme = 'stars' | 'snow' | 'rain' | 'off'

const props = withDefaults(
  defineProps<{
    theme?: AtmosphereTheme
    /** 雪花数量，默认克制，避免变成暴风雪 */
    snowCount?: number
    /** 雨丝数量 */
    rainCount?: number
  }>(),
  {
    theme: 'stars',
    snowCount: 20,
    rainCount: 22
  }
)

interface Flake {
  id: number
  top: number
  left: number
  size: number
  opacity: number
  duration: number
  delay: number
  drift: number
  rotate: number
  spin: number
}

interface Drop {
  id: number
  top: number
  left: number
  length: number
  width: number
  opacity: number
  duration: number
  delay: number
  tilt: number
  drift: number
}

interface Star {
  id: number
  top: number
  left: number
  size: number
  opacity: number
  twinkle: number
  twinkleDelay: number
  x1: number
  y1: number
  x2: number
  y2: number
  drift: number
  driftDelay: number
}

interface Trail {
  top: number
  left: number
  length: number
  tilt: number
  dx: number
  dy: number
  duration: number
  delay: number
}

const rand = (min: number, max: number) => min + Math.random() * (max - min)
const round = (value: number) => Math.round(value * 100) / 100

/* 雪花：整条顶栏均分槽位再抖动，避免纯随机聚在中间、左边空一截；
   负延迟让粒子一开始就散布在半空，不会齐刷刷起跳 */
const createFlakes = (count: number): Flake[] => {
  const slot = 72 / count
  return Array.from({ length: count }, (_, index) => {
    const duration = round(rand(11, 19))
    return {
      id: index,
      top: round(rand(-8, 100)),
      left: round(slot * (index + rand(0.12, 0.88))),
      size: round(rand(7, 14)),
      opacity: round(rand(0.5, 0.92)),
      duration,
      delay: round(-rand(0, duration)),
      drift: round(rand(-16, 16)),
      rotate: round(rand(0, 360)),
      spin: round(rand(-110, 110))
    }
  })
}

/* 细雨：同样按槽位铺开，越斜的雨丝横向位移越大，保证方向和倾角一致 */
const createDrops = (count: number): Drop[] => {
  const slot = 72 / count
  return Array.from({ length: count }, (_, index) => {
    const tilt = round(rand(6, 16))
    const duration = round(rand(1.4, 2.6))
    return {
      id: index,
      top: round(rand(-4, 100)),
      left: round(slot * (index + rand(0.1, 0.9))),
      length: round(rand(8, 16)),
      width: round(rand(2, 3)),
      opacity: round(rand(0.5, 0.8)),
      duration,
      delay: round(-rand(0, duration)),
      tilt,
      drift: round(-120 * Math.tan((tilt * Math.PI) / 180))
    }
  })
}

/* 星尘：每颗都有自己的位置、明暗节奏和两个随机漂移落点，不会整片一起摆 */
const createStars = (count: number): Star[] => {
  const slot = 70 / count
  return Array.from({ length: count }, (_, index) => {
    const drift = round(rand(16, 30))
    return {
      id: index,
      top: round(rand(6, 92)),
      left: round(slot * (index + rand(0.15, 0.85))),
      size: round(rand(2, 3.4)),
      opacity: round(rand(0.7, 0.98)),
      twinkle: round(rand(2.8, 5.6)),
      twinkleDelay: round(-rand(0, 5.6)),
      x1: round(rand(-7, 7)),
      y1: round(rand(-5, 5)),
      x2: round(rand(-7, 7)),
      y2: round(rand(-5, 5)),
      drift,
      driftDelay: round(-rand(0, drift))
    }
  })
}

const flakes = ref(createFlakes(props.snowCount))
const drops = ref(createDrops(props.rainCount))
const stars = ref(createStars(16))

/* 流星：一次只出现一颗，固定从左向右下划过；每轮结束再换一组位置/角度/长度 */
const TRAIL_CYCLE = 13

const randomTrail = (): Trail => {
  const tilt = round(rand(6, 18))
  const run = round(rand(130, 180))
  const radians = (tilt * Math.PI) / 180
  return {
    top: round(rand(4, 32)),
    left: round(rand(3, 38)),
    length: round(rand(64, 100)),
    tilt,
    dx: round(Math.cos(radians) * run),
    dy: round(Math.sin(radians) * run),
    duration: TRAIL_CYCLE,
    delay: round(-rand(0, TRAIL_CYCLE))
  }
}

const trail = ref(randomTrail())

/* 一轮播完换参数，但沿用原延迟，避免相位跳变 */
const rollTrail = () => {
  const delay = trail.value.delay
  trail.value = { ...randomTrail(), delay }
}

/* 每次切进雪花/细雨/星尘都重新掷一次点，观感不重样 */
watch(
  () => props.theme,
  (theme) => {
    if (theme === 'snow') flakes.value = createFlakes(props.snowCount)
    else if (theme === 'rain') drops.value = createDrops(props.rainCount)
    else if (theme === 'stars') {
      stars.value = createStars(16)
      trail.value = randomTrail()
    }
  }
)


const flakeStyle = (flake: Flake) => ({
  '--left': `${flake.left}%`,
  '--top': `${flake.top}%`,
  '--size': `${flake.size}px`,
  '--op': `${flake.opacity}`,
  '--dur': `${flake.duration}s`,
  '--delay': `${flake.delay}s`,
  '--drift': `${flake.drift}px`,
  '--r0': `${flake.rotate}deg`,
  '--spin': `${flake.spin}deg`
})

const dropStyle = (drop: Drop) => ({
  '--left': `${drop.left}%`,
  '--top': `${drop.top}%`,
  '--len': `${drop.length}px`,
  '--w': `${drop.width}px`,
  '--op': `${drop.opacity}`,
  '--dur': `${drop.duration}s`,
  '--delay': `${drop.delay}s`,
  '--tilt': `${drop.tilt}deg`,
  '--drift': `${drop.drift}px`
})

const starStyle = (star: Star) => ({
  '--left': `${star.left}%`,
  '--top': `${star.top}%`,
  '--size': `${star.size}px`,
  '--op': `${star.opacity}`,
  '--tw': `${star.twinkle}s`,
  '--tw-delay': `${star.twinkleDelay}s`,
  '--dx1': `${star.x1}px`,
  '--dy1': `${star.y1}px`,
  '--dx2': `${star.x2}px`,
  '--dy2': `${star.y2}px`,
  '--dr': `${star.drift}s`,
  '--dr-delay': `${star.driftDelay}s`
})

const trailStyle = (trail: Trail) => ({
  '--top': `${trail.top}%`,
  '--left': `${trail.left}%`,
  '--len': `${trail.length}px`,
  '--tilt': `${trail.tilt}deg`,
  '--dx': `${trail.dx}px`,
  '--dy': `${trail.dy}px`,
  '--dur': `${trail.duration}s`,
  '--delay': `${trail.delay}s`
})

const current = computed(() => (props.theme === 'off' ? '' : props.theme))
</script>

<template>
  <div class="topbar-atmosphere" aria-hidden="true">
    <Transition name="atm-fade" mode="out-in">
      <div v-if="current === 'snow'" key="snow" class="atm-layer">
        <i
          v-for="flake in flakes"
          :key="flake.id"
          class="atm-particle atm-flake"
          :style="flakeStyle(flake)"
        ></i>
      </div>

      <div v-else-if="current === 'rain'" key="rain" class="atm-layer">
        <i
          v-for="drop in drops"
          :key="drop.id"
          class="atm-particle atm-drop"
          :style="dropStyle(drop)"
        ></i>
      </div>

      <div v-else-if="current === 'stars'" key="stars" class="atm-layer">
        <i
          v-for="star in stars"
          :key="star.id"
          class="atm-dot"
          :style="starStyle(star)"
        ></i>
        <i class="atm-sparkle sp1"></i>
        <i class="atm-sparkle sp2"></i>
        <i class="atm-sparkle sp3"></i>
        <i
          class="atm-trail"
          :style="trailStyle(trail)"
          @animationiteration="rollTrail"
        ></i>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.topbar-atmosphere {
  position: absolute;
  inset: 0;
  z-index: -1;
  overflow: hidden;
  pointer-events: none;
  /* 浅色主题下的雪花/雨丝配色；深色主题覆盖色值变量即可 */
  --flake: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cdefs%3E%3Cg id='a'%3E%3Cpath d='M12 3.2V12'/%3E%3Cpath d='M12 6.9l-1.7-1.7M12 6.9l1.7-1.7'/%3E%3C/g%3E%3C/defs%3E%3Cg fill='none' stroke-linecap='round' stroke='%234f76bd' stroke-opacity='.62' stroke-width='4'%3E%3Cuse href='%23a'/%3E%3Cuse href='%23a' transform='rotate(60 12 12)'/%3E%3Cuse href='%23a' transform='rotate(120 12 12)'/%3E%3Cuse href='%23a' transform='rotate(180 12 12)'/%3E%3Cuse href='%23a' transform='rotate(240 12 12)'/%3E%3Cuse href='%23a' transform='rotate(300 12 12)'/%3E%3C/g%3E%3Cg fill='none' stroke-linecap='round' stroke='%23fff' stroke-width='1.4'%3E%3Cuse href='%23a'/%3E%3Cuse href='%23a' transform='rotate(60 12 12)'/%3E%3Cuse href='%23a' transform='rotate(120 12 12)'/%3E%3Cuse href='%23a' transform='rotate(180 12 12)'/%3E%3Cuse href='%23a' transform='rotate(240 12 12)'/%3E%3Cuse href='%23a' transform='rotate(300 12 12)'/%3E%3C/g%3E%3C/svg%3E");
  --brand-rgb: 53, 109, 243;
  --ink-rgb: 43, 88, 200;
  --sparkle: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 1.8Q13.2 9.6 22.2 12Q13.2 14.4 12 22.2Q10.8 14.4 1.8 12Q10.8 9.6 12 1.8Z' fill='%235d84c9' fill-opacity='.9'/%3E%3C/svg%3E");
  -webkit-mask-image: linear-gradient(100deg, #000 0%, #000 44%, transparent 78%);
  mask-image: linear-gradient(100deg, #000 0%, #000 44%, transparent 78%);
}

.atm-layer {
  position: absolute;
  inset: 0;
}

.atm-particle {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  display: block;
  opacity: 0;
  animation-delay: var(--delay, 0s);
  animation-duration: var(--dur, 10s);
  animation-timing-function: linear;
  animation-iteration-count: infinite;
  will-change: transform;
}

/* ——— 雪花：整朵缓慢下落，左右飘、自身慢转 ——— */
.atm-flake {
  width: var(--size, 10px);
  height: var(--size, 10px);
  background: var(--flake) center / contain no-repeat;
  animation-name: atm-snow-fall;
}

@keyframes atm-snow-fall {
  0% {
    transform: translate3d(0, -60px, 0) rotate(var(--r0, 0deg));
    opacity: 0;
  }

  8%,
  88% {
    opacity: var(--op, 0.6);
  }

  30% {
    transform: translate3d(calc(var(--drift, 0px) * 0.6), -24px, 0)
      rotate(calc(var(--r0, 0deg) + var(--spin, 0deg) * 0.3));
  }

  55% {
    transform: translate3d(var(--drift, 0px), 6px, 0)
      rotate(calc(var(--r0, 0deg) + var(--spin, 0deg) * 0.55));
  }

  80% {
    transform: translate3d(calc(var(--drift, 0px) * 0.25), 36px, 0)
      rotate(calc(var(--r0, 0deg) + var(--spin, 0deg) * 0.8));
  }

  100% {
    transform: translate3d(0, 60px, 0) rotate(calc(var(--r0, 0deg) + var(--spin, 0deg)));
    opacity: 0;
  }
}

/* ——— 细雨：细长半透明雨丝，斜向匀速下落 ——— */
.atm-drop {
  width: var(--w, 2px);
  height: var(--len, 12px);
  /* 用椭圆径向渐变代替实心条：四边都收淡，落下时是柔和雨丝而不是硬线条 */
  background: radial-gradient(
    50% 50% at 50% 50%,
    rgba(var(--brand-rgb), 0.85) 0%,
    rgba(var(--brand-rgb), 0.45) 42%,
    rgba(var(--brand-rgb), 0) 100%
  );
  animation-name: atm-drop-fall;
}

@keyframes atm-drop-fall {
  0% {
    transform: translate3d(0, -30px, 0) rotate(var(--tilt, 10deg));
    opacity: 0;
  }

  12%,
  88% {
    opacity: var(--op, 0.3);
  }

  100% {
    transform: translate3d(var(--drift, -20px), 90px, 0) rotate(var(--tilt, 10deg));
    opacity: 0;
  }
}

/* ——— 星尘：光点各自独立随机漂移 + 自己的明暗节奏，不再整层一起左右摆 ——— */
.atm-dot {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  width: var(--size, 2px);
  height: var(--size, 2px);
  border-radius: 50%;
  background: rgba(var(--ink-rgb), 0.95);
  box-shadow: 0 0 5px 0.5px rgba(var(--brand-rgb), 0.42);
  opacity: 0.5;
  animation:
    atm-dot-twinkle var(--tw, 4s) ease-in-out infinite,
    atm-dot-drift var(--dr, 26s) ease-in-out infinite;
  animation-delay: var(--tw-delay, 0s), var(--dr-delay, 0s);
  will-change: transform, opacity;
}

@keyframes atm-dot-twinkle {
  0%,
  100% {
    opacity: 0.32;
  }

  50% {
    opacity: var(--op, 0.9);
  }
}

/* 两个随机落点组成的漂移路径：每颗星星幅度、方向、时长都不同 */
@keyframes atm-dot-drift {
  0%,
  100% {
    transform: translate3d(0, 0, 0);
  }

  32% {
    transform: translate3d(var(--dx1, 3px), var(--dy1, -2px), 0);
  }

  68% {
    transform: translate3d(var(--dx2, -4px), var(--dy2, 3px), 0);
  }
}

/* 四角星光：在星点之间点几颗真正的星星，错峰亮起、轻微转动 */
.atm-sparkle {
  position: absolute;
  background: var(--sparkle) center / contain no-repeat;
  opacity: 0.5;
  animation: atm-sparkle 6s ease-in-out infinite;
}

.atm-sparkle.sp1 {
  top: 16%;
  left: 8%;
  width: 11px;
  height: 11px;
  animation-delay: -0.8s;
}

.atm-sparkle.sp2 {
  top: 64%;
  left: 21%;
  width: 7px;
  height: 7px;
  animation-duration: 7.5s;
  animation-delay: -3.4s;
}

.atm-sparkle.sp3 {
  top: 36%;
  left: 37%;
  width: 8px;
  height: 8px;
  animation-duration: 5s;
  animation-delay: -5.1s;
}

@keyframes atm-sparkle {
  0%,
  100% {
    opacity: 0.22;
    transform: rotate(-10deg) scale(0.8);
  }

  50% {
    opacity: 0.95;
    transform: rotate(10deg) scale(1.12);
  }
}

/* 流星：尾迹 + 亮头，位置、角度、长度、落点、周期都由内联变量随机决定 */
.atm-trail {
  position: absolute;
  top: var(--top, 20%);
  left: var(--left, 8%);
  width: var(--len, 90px);
  height: 2px;
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    transparent,
    rgba(var(--brand-rgb), 0.35) 30%,
    rgba(var(--brand-rgb), 0.7) 72%,
    rgba(var(--brand-rgb), 1) 94%,
    transparent 100%
  );
  box-shadow: 0 0 6px rgba(var(--brand-rgb), 0.35);
  opacity: 0;
  transform-origin: 0 50%;
  animation: atm-trail-shoot var(--dur, 13s) ease-in infinite;
  animation-delay: var(--delay, 0s);
  will-change: transform, opacity;
}

/* 亮头：尾巴尽头的蓝色光点，比尾迹更实，用来指示方向 */
.atm-trail::after {
  content: '';
  position: absolute;
  right: 0;
  top: 50%;
  width: 3px;
  height: 3px;
  margin-top: -1.5px;
  border-radius: 50%;
  background: rgb(var(--brand-rgb));
  box-shadow: 0 0 6px 1px rgba(var(--brand-rgb), 0.6);
}

@keyframes atm-trail-shoot {
  0%,
  82% {
    opacity: 0;
    transform: translate3d(0, 0, 0) rotate(var(--tilt, 12deg));
  }

  85% {
    opacity: 0;
  }

  90% {
    opacity: 1;
  }

  95% {
    opacity: 0.7;
  }

  100% {
    opacity: 0;
    transform: translate3d(var(--dx, 160px), var(--dy, 40px), 0) rotate(var(--tilt, 12deg));
  }
}

/* 主题切换：先淡出旧层再淡入新层 */
.atm-fade-enter-active,
.atm-fade-leave-active {
  transition: opacity 0.26s ease;
}

.atm-fade-enter-from,
.atm-fade-leave-to {
  opacity: 0;
}

/* 深色主题（若外层加了 .dark）：星点与雨丝换成浅蓝，雪花本身的白色描边两边都适配 */
:global(.dark) .topbar-atmosphere {
  --ink-rgb: 176, 198, 255;
  --brand-rgb: 150, 182, 255;
}

/* 降低动态偏好：粒子直接不渲染，星点保留静态微光 */
@media (prefers-reduced-motion: reduce) {
  .atm-particle,
  .atm-trail {
    display: none;
  }

  .atm-dot,
  .atm-sparkle {
    animation: none;
  }

  .atm-dot {
    opacity: 0.5;
  }

  .atm-sparkle {
    opacity: 0.45;
  }
}
</style>
