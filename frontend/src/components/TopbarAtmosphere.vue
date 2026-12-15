<script setup lang="ts">
/**
 * 顶栏氛围层：星尘 / 雪花 / 细雨，纯 CSS 动画 + transform/opacity。
 * 刻意不用定时器或逐帧计算：粒子只在挂载时随机生成一次，之后交给合成层跑，
 * 组件卸载时 DOM 一起销毁，动画随之停止，无额外资源需要手动清理。
 */
import { computed, ref, watch } from 'vue'

type AtmosphereTheme = 'stars' | 'snow' | 'rain' | 'aurora' | 'ambient' | 'off'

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
    rainCount: 30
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
  sway: number
  swayDuration: number
  swayDelay: number
  spinDuration: number
  spinDelay: number
  rotate: number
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

interface Meteor {
  top: number
  left: number
  length: number
  tilt: number
  dx: number
  dy: number
  duration: number
  delay: number
}

interface Sparkle {
  id: number
  top: number
  left: number
  size: number
  duration: number
  delay: number
}

type ShapeKind = 'ring' | 'star' | 'starline' | 'heart' | 'cross'

interface Shape {
  id: number
  kind: ShapeKind
  top: number
  left: number
  size: number
  opacity: number
  drift: number
  driftDelay: number
  x1: number
  y1: number
  x2: number
  y2: number
  rotate: number
  spin: number
}

const rand = (min: number, max: number) => min + Math.random() * (max - min)
const round = (value: number) => Math.round(value * 100) / 100

/* 雪花：外层匀速下落，内层做小幅、长周期的摆动和自转。
   摆动幅度要远小于下落速度，否则会像羽毛一样左右横飘、看着像悬停。 */
const createFlakes = (count: number): Flake[] => {
  const slot = 72 / count
  return Array.from({ length: count }, (_, index) => {
    const duration = round(rand(7, 11))
    const swayDuration = round(rand(7, 11))
    const spinDuration = round(rand(16, 24))
    return {
      id: index,
      top: round(rand(-8, 100)),
      left: round(slot * (index + rand(0.12, 0.88))),
      size: round(rand(10, 17)),
      opacity: round(rand(0.5, 0.92)),
      duration,
      delay: round(-rand(0, duration)),
      sway: round(rand(4, 9)),
      swayDuration,
      swayDelay: round(-rand(0, swayDuration)),
      spinDuration,
      spinDelay: round(-rand(0, spinDuration)),
      rotate: round(rand(0, 360))
    }
  })
}

/* 细雨：统一风向和流速区间，避免每条雨丝各飘各的、看起来乱 */
const createDrops = (count: number): Drop[] => {
  const slot = 72 / count
  return Array.from({ length: count }, (_, index) => {
    const tilt = round(rand(9, 13))
    const duration = round(rand(1.5, 2.1))
    return {
      id: index,
      top: round(rand(-4, 100)),
      left: round(slot * (index + rand(0.1, 0.9))),
      length: round(rand(10, 15)),
      width: round(rand(2.2, 3)),
      opacity: round(rand(0.55, 0.78)),
      duration,
      delay: round(-rand(0, duration)),
      tilt,
      drift: round(-120 * Math.tan((tilt * Math.PI) / 180))
    }
  })
}

/* 星尘：位置完全随机撒点（不再按槽位均匀铺开），尺寸/亮度分成小暗星与少量亮星，
   每颗都有自己的明暗节奏和两个随机漂移落点，避免看起来像按格子排列 */
const createStars = (count: number): Star[] => {
  const list = Array.from({ length: count }, (_, index) => {
    const drift = round(rand(5.5, 11.5))
    const bright = Math.random() < 0.28
    return {
      id: index,
      top: round(rand(4, 94)),
      left: round(rand(2, 70)),
      size: round(bright ? rand(2.8, 3.9) : rand(1.5, 2.7)),
      opacity: round(bright ? rand(0.86, 1) : rand(0.5, 0.85)),
      twinkle: round(rand(1.6, 4.8)),
      twinkleDelay: round(-rand(0, 5)),
      x1: round(rand(-24, 24)),
      y1: round(rand(-14, 14)),
      x2: round(rand(-24, 24)),
      y2: round(rand(-14, 14)),
      drift,
      driftDelay: round(-rand(0, drift))
    }
  })
  /* 找出运动最快、闪得最急、幅度最大的那一颗，单独收一点力度，避免它格外抢眼 */
  const hotScore = (star: Star) =>
    (11.5 - star.drift) / 6 +
    (4.8 - star.twinkle) / 3.2 +
    (Math.abs(star.x1) + Math.abs(star.y1) + Math.abs(star.x2) + Math.abs(star.y2)) / 76
  const hottestIndex = list.reduce(
    (best, star, index) => (hotScore(star) > hotScore(list[best]) ? index : best),
    0
  )
  const hottest = list[hottestIndex]
  list[hottestIndex] = {
    ...hottest,
    twinkle: round(hottest.twinkle * 1.3),
    drift: round(hottest.drift * 1.3),
    x1: round(hottest.x1 * 0.7),
    y1: round(hottest.y1 * 0.7),
    x2: round(hottest.x2 * 0.7),
    y2: round(hottest.y2 * 0.7),
    opacity: round(hottest.opacity * 0.9)
  }
  return list
}

/* 四角星光位置/大小/节奏也随机，每次进入星尘都是新布局 */
const createSparkles = (count: number): Sparkle[] =>
  Array.from({ length: count }, (_, index) => {
    const duration = round(rand(3.6, 6.4))
    return {
      id: index,
      top: round(rand(6, 88)),
      left: round(rand(3, 39)),
      size: round(rand(6, 12)),
      duration,
      delay: round(-rand(0, duration))
    }
  })

const STAR_COUNT = 18
const SPARKLE_COUNT = 4
const flakes = ref(createFlakes(props.snowCount))
const drops = ref(createDrops(props.rainCount))
const stars = ref(createStars(STAR_COUNT))
const sparkles = ref(createSparkles(SPARKLE_COUNT))

/* 氛围形粒子：圆环、实心星、空心星混排，尺寸偏大、透明度偏低，单独成主题 */
function shuffle<T>(items: T[]): T[] {
  const list = [...items]
  for (let i = list.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1))
    const temp = list[i]
    list[i] = list[j]
    list[j] = temp
  }
  return list
}

/* 形粒子摆放时的简易碰撞检测：把 % 坐标换算成参考像素，圆与圆不相交才算空位。
   顶栏实际宽度不方便逐帧测量，用 1200×56 的参考画布近似即可，配合一点间距余量足够避免明显重叠。 */
const REF_WIDTH = 1200
const REF_HEIGHT = 56
const SAFE_GAP = 14

const spotFree = (top: number, left: number, size: number, others: Shape[]) =>
  others.every((other) => {
    const dx = ((left - other.left) / 100) * REF_WIDTH
    const dy = ((top - other.top) / 100) * REF_HEIGHT
    const minDistance = (size + other.size) / 2 + SAFE_GAP
    return Math.hypot(dx, dy) >= minDistance
  })

const pickSpot = (size: number, others: Shape[], fallbackLeft: number) => {
  let top = round(rand(8, 86))
  let left = round(fallbackLeft)
  for (let attempt = 0; attempt < 24 && !spotFree(top, left, size, others); attempt += 1) {
    top = round(rand(8, 86))
    left = round(rand(3, 70))
  }
  return { top, left }
}

const createShapes = (count: number): Shape[] => {
  const base: ShapeKind[] = ['ring', 'star', 'starline', 'heart', 'cross']
  const kinds = shuffle(
    Array.from({ length: count }, (_, index) => base[index % base.length])
  )
  const slot = 70 / count
  const placed: Shape[] = []
  kinds.forEach((kind, index) => {
    const drift = round(rand(7, 13))
    const size = round(
      kind === 'ring' ? rand(12, 20) : kind === 'cross' ? rand(9, 13) : rand(10, 16)
    )
    /* 爱心倒过来就不像爱心了：固定直立，不参与随机初始角和自转 */
    const upright = kind === 'heart'
    const { top, left } = pickSpot(size, placed, slot * (index + rand(0.15, 0.85)))
    placed.push({
      id: index,
      kind,
      top,
      left,
      size,
      opacity: round(rand(0.6, 0.86)),
      drift,
      driftDelay: round(-rand(0, drift)),
      x1: round(rand(-22, 22)),
      y1: round(rand(-12, 12)),
      x2: round(rand(-22, 22)),
      y2: round(rand(-12, 12)),
      rotate: upright ? 0 : round(rand(0, 360)),
      spin: upright ? 0 : round(rand(-120, 120))
    })
  })
  return placed
}

const shapes = ref(createShapes(15))

/* 每颗形粒子一轮呼吸结束时换一个随机位置，换之前同样做碰撞检测 */
const respawnShape = (id: number) => {
  const current = shapes.value.find((shape) => shape.id === id)
  if (!current) return
  const others = shapes.value.filter((shape) => shape.id !== id)
  const { top, left } = pickSpot(current.size, others, rand(3, 70))
  shapes.value = shapes.value.map((shape) =>
    shape.id === id ? { ...shape, top, left } : shape
  )
}

/* 流星：每 ~20s 划过一颗，切进星尘时另有一颗立即划过。
   SHOW_METEOR 控制是否还有循环，METEOR_CYCLE 越大出现越少。 */
const SHOW_METEOR = true
const METEOR_CYCLE = 20

const randomMeteor = (): Meteor => {
  const tilt = round(rand(6, 18))
  const run = round(rand(150, 200))
  const radians = (tilt * Math.PI) / 180
  return {
    top: round(rand(4, 30)),
    left: round(rand(3, 36)),
    length: round(rand(64, 100)),
    tilt,
    dx: round(Math.cos(radians) * run),
    dy: round(Math.sin(radians) * run),
    duration: METEOR_CYCLE,
    /* 0 延迟：第一次出现约在 22s 后，避免和切入时的即兴流星撞在一起 */
    delay: 0
  }
}

const meteor = ref(randomMeteor())

/* 一轮播完换参数，但沿用原延迟，避免相位跳变 */
const rollMeteor = () => {
  const delay = meteor.value.delay
  meteor.value = { ...randomMeteor(), delay }
}

/* 每次切进雪花/细雨/星尘/氛围都重新掷一次点，观感不重样 */
watch(
  () => props.theme,
  (theme) => {
    if (theme === 'snow') flakes.value = createFlakes(props.snowCount)
    else if (theme === 'rain') drops.value = createDrops(props.rainCount)
    else if (theme === 'ambient') shapes.value = createShapes(15)
    else if (theme === 'stars') {
      stars.value = createStars(STAR_COUNT)
      sparkles.value = createSparkles(SPARKLE_COUNT)
      meteor.value = randomMeteor()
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
  '--sway': `${flake.sway}px`,
  '--sway-dur': `${flake.swayDuration}s`,
  '--sway-delay': `${flake.swayDelay}s`,
  '--spin-dur': `${flake.spinDuration}s`,
  '--spin-delay': `${flake.spinDelay}s`,
  '--r0': `${flake.rotate}deg`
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

const sparkleStyle = (sparkle: Sparkle) => ({
  '--left': `${sparkle.left}%`,
  '--top': `${sparkle.top}%`,
  '--size': `${sparkle.size}px`,
  '--dur': `${sparkle.duration}s`,
  '--delay': `${sparkle.delay}s`
})

const shapeStyle = (shape: Shape) => ({
  '--top': `${shape.top}%`,
  '--left': `${shape.left}%`,
  '--size': `${shape.size}px`,
  '--op': `${shape.opacity}`,
  '--dr': `${shape.drift}s`,
  '--dr-delay': `${shape.driftDelay}s`,
  '--dx1': `${shape.x1}px`,
  '--dy1': `${shape.y1}px`,
  '--dx2': `${shape.x2}px`,
  '--dy2': `${shape.y2}px`,
  '--r0': `${shape.rotate}deg`,
  '--spin': `${shape.spin}deg`
})

const meteorStyle = (item: Meteor) => ({
  '--top': `${item.top}%`,
  '--left': `${item.left}%`,
  '--len': `${item.length}px`,
  '--tilt': `${item.tilt}deg`,
  '--dx': `${item.dx}px`,
  '--dy': `${item.dy}px`,
  '--dur': `${item.duration}s`,
  '--delay': `${item.delay}s`
})

const current = computed(() => (props.theme === 'off' ? '' : props.theme))
</script>

<template>
  <div class="topbar-atmosphere" :class="current ? `is-${current}` : ''" aria-hidden="true">
    <div class="atm-field">
      <Transition name="atm-fade" mode="out-in">
        <div v-if="current === 'snow'" key="snow" class="atm-layer">
          <span
            v-for="flake in flakes"
            :key="flake.id"
            class="atm-snow"
            :style="flakeStyle(flake)"
          >
            <i class="atm-snow-flake"></i>
          </span>
        </div>

        <div v-else-if="current === 'rain'" key="rain" class="atm-layer">
          <i
            v-for="drop in drops"
            :key="drop.id"
            class="atm-particle atm-drop"
            :style="dropStyle(drop)"
          ></i>
        </div>

        <div v-else-if="current === 'aurora'" key="aurora" class="atm-layer">
          <i class="atm-aurora-band b1"></i>
          <i class="atm-aurora-band b2"></i>
        </div>

        <div v-else-if="current === 'ambient'" key="ambient" class="atm-layer">
          <i
            v-for="shape in shapes"
            :key="`shape-${shape.id}`"
            class="atm-shape"
            :class="`is-${shape.kind}`"
            :style="shapeStyle(shape)"
            @animationiteration="respawnShape(shape.id)"
          ></i>
        </div>

        <div v-else-if="current === 'stars'" key="stars" class="atm-layer">
          <i
            v-for="star in stars"
            :key="star.id"
            class="atm-dot"
            :style="starStyle(star)"
          ></i>
          <i
            v-for="sparkle in sparkles"
            :key="`sparkle-${sparkle.id}`"
            class="atm-sparkle"
            :style="sparkleStyle(sparkle)"
          ></i>
          <span
            v-if="SHOW_METEOR"
            class="atm-meteor"
            :style="meteorStyle(meteor)"
            @animationiteration="rollMeteor"
          >
            <i class="atm-meteor-tail"></i>
            <i class="atm-meteor-head"></i>
          </span>
          <!-- 切进「星尘」时立即划过一颗，不等低频循环 -->
          <span class="atm-meteor atm-meteor-intro" :style="meteorStyle(meteor)">
            <i class="atm-meteor-tail"></i>
            <i class="atm-meteor-head"></i>
          </span>
        </div>
      </Transition>
    </div>

    <!-- 底边流光只属于极光主题：切进来先立刻扫一次，之后按周期循环 -->
    <template v-if="current === 'aurora'">
      <i class="atm-sweep atm-sweep-intro"></i>
      <i class="atm-sweep"></i>
    </template>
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
  /* 氛围形粒子：圆环 / 实心五角星 / 空心五角星 */
  --ring: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Ccircle cx='12' cy='12' r='8' fill='none' stroke='%235d84c9' stroke-opacity='.95' stroke-width='1.7'/%3E%3C/svg%3E");
  --star-solid: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 3L14.23 8.93L20.56 9.22L15.61 13.17L17.29 19.28L12 15.8L6.71 19.28L8.39 13.17L3.44 9.22L9.77 8.93Z' fill='%235d84c9' fill-opacity='.95'/%3E%3C/svg%3E");
  --star-line: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 3L14.23 8.93L20.56 9.22L15.61 13.17L17.29 19.28L12 15.8L6.71 19.28L8.39 13.17L3.44 9.22L9.77 8.93Z' fill='none' stroke='%235d84c9' stroke-opacity='.95' stroke-width='1.6' stroke-linejoin='round'/%3E%3C/svg%3E");
  /* 空心爱心 / 十字光点 */
  --heart: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z' fill='none' stroke='%235d84c9' stroke-opacity='.95' stroke-width='1.5' stroke-linejoin='round' stroke-linecap='round'/%3E%3C/svg%3E");
  --cross: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M10.9 2h2.2v8.9H22v2.2h-8.9V22h-2.2v-8.9H2v-2.2h8.9z' fill='%235d84c9' fill-opacity='.92'/%3E%3C/svg%3E");
}

/* 粒子层单独做右侧渐隐遮罩，底边的流光不受影响 */
.atm-field {
  position: absolute;
  inset: 0;
  overflow: hidden;
  -webkit-mask-image: linear-gradient(100deg, #000 0%, #000 44%, transparent 78%);
  mask-image: linear-gradient(100deg, #000 0%, #000 44%, transparent 78%);
}

/* 极光两边都收淡、只在顶栏中部有存在感，避免和白色侧栏、右侧操作区之间出现硬边 */
.is-aurora .atm-field {
  -webkit-mask-image: linear-gradient(90deg, transparent 0%, #000 16%, #000 58%, transparent 92%);
  mask-image: linear-gradient(90deg, transparent 0%, #000 16%, #000 58%, transparent 92%);
}

/* 底边发丝线上的流光：约 6s 一轮，后段掠过头部 */
.atm-sweep {
  position: absolute;
  left: 0;
  bottom: 0;
  width: 220px;
  height: 1px;
  background: linear-gradient(
    90deg,
    transparent,
    rgba(var(--brand-rgb), 0.7) 50%,
    transparent
  );
  opacity: 0;
  animation: atm-sweep 6s ease-in-out infinite;
  will-change: transform, opacity;
}

@keyframes atm-sweep {
  0%,
  52% {
    transform: translate3d(-220px, 0, 0);
    opacity: 0;
  }

  60% {
    opacity: 1;
  }

  90% {
    opacity: 0.55;
  }

  100% {
    transform: translate3d(100vw, 0, 0);
    opacity: 0;
  }
}

/* 切进「极光」时的第一次流光：不等 6s 周期，立刻从左扫到右 */
.atm-sweep-intro {
  animation: atm-sweep-intro 1.7s ease-out 1 both;
}

@keyframes atm-sweep-intro {
  0% {
    transform: translate3d(-220px, 0, 0);
    opacity: 0;
  }

  14% {
    opacity: 1;
  }

  80% {
    opacity: 0.75;
  }

  100% {
    transform: translate3d(100vw, 0, 0);
    opacity: 0;
  }
}

/* ——— 极光：两条冷色光带整体缓慢横移，上下也收淡 ———
   之前只动 background-position，色带内又是大片近似平色，移动时像素几乎没变化，
   所以“看不出在动”；改成整体 transform 平移 + 更明显的明暗起伏才有动感。 */
.atm-aurora-band {
  position: absolute;
  inset: -20% -12%;
  background-repeat: no-repeat;
  background-size: 100% 100%;
  /* 只在顶栏上半部有颜色，往下淡出，不会和下方标签栏形成色带断层 */
  -webkit-mask-image: linear-gradient(180deg, #000 0%, #000 30%, transparent 88%);
  mask-image: linear-gradient(180deg, #000 0%, #000 30%, transparent 88%);
  animation: atm-aurora-drift 13s ease-in-out infinite alternate;
  will-change: transform, opacity;
}

.atm-aurora-band.b1 {
  background-image: linear-gradient(
    100deg,
    transparent 4%,
    rgba(94, 196, 255, 0.22) 24%,
    rgba(124, 140, 255, 0.08) 46%,
    rgba(92, 200, 255, 0.18) 64%,
    transparent 96%
  );
}

.atm-aurora-band.b2 {
  background-image: linear-gradient(
    80deg,
    transparent 3%,
    rgba(120, 225, 220, 0.16) 30%,
    rgba(140, 160, 255, 0.07) 52%,
    rgba(120, 200, 255, 0.14) 70%,
    transparent 97%
  );
  animation-duration: 18s;
  animation-delay: -12s;
  animation-direction: alternate-reverse;
}

/* 整体平移 + 明暗呼吸，平移量按光带自身宽度算，约顶栏宽度的 ±9% */
@keyframes atm-aurora-drift {
  0% {
    transform: translate3d(-7%, 0, 0);
    opacity: 0.55;
  }

  45% {
    opacity: 1;
  }

  100% {
    transform: translate3d(7%, 0, 0);
    opacity: 0.75;
  }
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

/* ——— 雪花：外层负责匀速下落，内层负责左右摆动和自转 ———
   摆动的横向坐标如果和下落写在同一个关键帧里，只能做折线，看起来一顿一顿的；
   拆成两层后，摆动用 alternate + ease-in-out 往复，才是连续的飘。 */
.atm-snow {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  width: var(--size, 12px);
  height: var(--size, 12px);
  opacity: 0;
  animation: atm-snow-fall var(--dur, 14s) linear infinite;
  animation-delay: var(--delay, 0s);
  will-change: transform, opacity;
}

@keyframes atm-snow-fall {
  0% {
    transform: translate3d(0, -70px, 0);
    opacity: 0;
  }

  8%,
  88% {
    opacity: var(--op, 0.6);
  }

  100% {
    transform: translate3d(0, 70px, 0);
    opacity: 0;
  }
}

.atm-snow-flake {
  display: block;
  width: 100%;
  height: 100%;
  background: var(--flake) center / contain no-repeat;
  animation:
    atm-snow-sway var(--sway-dur, 4.5s) ease-in-out infinite alternate,
    atm-snow-spin var(--spin-dur, 12s) linear infinite;
  animation-delay: var(--sway-delay, 0s), var(--spin-delay, 0s);
}

/* 两端自动缓入缓出，像被风慢慢推着换方向，而不是在中间折返 */
@keyframes atm-snow-sway {
  from {
    transform: translate3d(calc(var(--sway, 16px) * -1), 0, 0);
  }

  to {
    transform: translate3d(var(--sway, 16px), 0, 0);
  }
}

/* 自身缓慢自转，用独立的 rotate 属性，和横向摆动互不覆盖 */
@keyframes atm-snow-spin {
  from {
    rotate: var(--r0, 0deg);
  }

  to {
    rotate: calc(var(--r0, 0deg) + 360deg);
  }
}

/* ——— 细雨：细长半透明雨丝，斜向匀速下落 ——— */
.atm-drop {
  width: var(--w, 2px);
  height: var(--len, 12px);
  /* 用椭圆径向渐变代替实心条：四边都收淡，落下时是柔和雨丝而不是硬线条 */
  background: radial-gradient(
    50% 50% at 50% 50%,
    rgba(var(--brand-rgb), 0.95) 0%,
    rgba(var(--brand-rgb), 0.55) 42%,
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

/* ——— 氛围形粒子：圆环、实心星、空心星，比星点大而淡，慢飘慢转 ——— */
.atm-shape {
  position: absolute;
  top: var(--top, 0);
  left: var(--left, 0);
  width: var(--size, 10px);
  height: var(--size, 10px);
  background-repeat: no-repeat;
  background-position: center;
  background-size: contain;
  opacity: 0;
  rotate: var(--r0, 0deg);
  animation: atm-shape-life var(--dr, 18s) ease-in-out infinite;
  animation-delay: var(--dr-delay, 0s);
  will-change: transform, opacity;
}

.atm-shape.is-ring {
  background-image: var(--ring);
}

.atm-shape.is-star {
  background-image: var(--star-solid);
}

.atm-shape.is-starline {
  background-image: var(--star-line);
}

.atm-shape.is-heart {
  background-image: var(--heart);
}

.atm-shape.is-cross {
  background-image: var(--cross);
}

/* 一次“生命”：淡入 → 漂移两个随机落点 → 淡出；结束时由 JS 换到新位置 */
@keyframes atm-shape-life {
  0% {
    transform: translate3d(0, 0, 0);
    rotate: var(--r0, 0deg);
    scale: 0.86;
    opacity: 0;
  }

  14% {
    opacity: var(--op, 0.6);
  }

  33% {
    transform: translate3d(var(--dx1, 4px), var(--dy1, -3px), 0);
  }

  55% {
    scale: 1.08;
    opacity: calc(var(--op, 0.6) * 0.65);
  }

  70% {
    transform: translate3d(var(--dx2, -3px), var(--dy2, 3px), 0);
  }

  86% {
    opacity: var(--op, 0.6);
  }

  100% {
    transform: translate3d(0, 0, 0);
    rotate: calc(var(--r0, 0deg) + var(--spin, 0deg));
    scale: 0.9;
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
    opacity: 0.2;
    scale: 0.82;
  }

  50% {
    opacity: var(--op, 0.9);
    scale: 1.14;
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

/* 星光：在星点之间点几颗真正的星星，位置/大小/节奏随机，错峰亮起、轻微转动 */
.atm-sparkle {
  position: absolute;
  top: var(--top, 20%);
  left: var(--left, 10%);
  width: var(--size, 9px);
  height: var(--size, 9px);
  background: var(--sparkle) center / contain no-repeat;
  opacity: 0.5;
  animation: atm-sparkle var(--dur, 5s) ease-in-out infinite;
  animation-delay: var(--delay, 0s);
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

/* 流星：头部光点带着身后的尾迹飞，尾迹在飞行中拉伸/收回，不是整条线平移 */
.atm-meteor {
  position: absolute;
  top: var(--top, 18%);
  left: var(--left, 10%);
  width: 0;
  height: 0;
  opacity: 0;
  transform-origin: 0 0;
  animation: atm-meteor-fly var(--dur, 9s) linear infinite;
  animation-delay: var(--delay, 0s);
  will-change: transform, opacity;
}

.atm-meteor-tail {
  position: absolute;
  right: 0;
  top: -1px;
  width: var(--len, 84px);
  height: 2px;
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    transparent,
    rgba(var(--brand-rgb), 0.18) 24%,
    rgba(var(--brand-rgb), 0.62) 70%,
    rgba(var(--brand-rgb), 1) 97%,
    transparent 100%
  );
  transform-origin: 100% 50%;
  animation: atm-meteor-tail var(--dur, 9s) ease-out infinite;
  animation-delay: var(--delay, 0s);
}

/* 尾迹从短到长再回收，配合头部飞行才有“划过”的感觉 */
@keyframes atm-meteor-tail {
  0%,
  86% {
    transform: scaleX(0.35);
    opacity: 0.7;
  }

  93% {
    transform: scaleX(1);
    opacity: 1;
  }

  100% {
    transform: scaleX(0.72);
    opacity: 0.4;
  }
}

.atm-meteor-head {
  position: absolute;
  left: -1.5px;
  top: -1.5px;
  width: 3px;
  height: 3px;
  border-radius: 50%;
  background: rgb(var(--brand-rgb));
  box-shadow: 0 0 6px 1px rgba(var(--brand-rgb), 0.55);
}

@keyframes atm-meteor-fly {
  0%,
  86% {
    opacity: 0;
    transform: translate3d(0, 0, 0) rotate(var(--tilt, 12deg));
  }

  88% {
    opacity: 0;
  }

  92% {
    opacity: 1;
  }

  96% {
    opacity: 0.85;
  }

  100% {
    opacity: 0;
    transform: translate3d(var(--dx, 170px), var(--dy, 40px), 0) rotate(var(--tilt, 12deg));
  }
}

/* 切进星尘时的一次性流星：1.3s 内直接划过，不进入低频循环 */
.atm-meteor-intro {
  animation: atm-meteor-fly-once 1.3s ease-out 1 both;
}

.atm-meteor-intro .atm-meteor-tail {
  animation: atm-meteor-tail-once 1.3s ease-out 1 both;
}

@keyframes atm-meteor-fly-once {
  0% {
    opacity: 0;
    transform: translate3d(0, 0, 0) rotate(var(--tilt, 12deg));
  }

  8% {
    opacity: 1;
  }

  88% {
    opacity: 0.9;
  }

  100% {
    opacity: 0;
    transform: translate3d(var(--dx, 170px), var(--dy, 40px), 0) rotate(var(--tilt, 12deg));
  }
}

@keyframes atm-meteor-tail-once {
  0% {
    transform: scaleX(0.45);
    opacity: 0.5;
  }

  35% {
    transform: scaleX(1);
    opacity: 1;
  }

  100% {
    transform: scaleX(0.9);
    opacity: 0.5;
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
  .atm-snow,
  .atm-meteor,
  .atm-sweep {
    display: none;
  }

  .atm-aurora-band {
    animation: none;
  }

  .atm-dot,
  .atm-sparkle,
  .atm-shape {
    animation: none;
  }

  .atm-dot {
    opacity: 0.5;
  }

  .atm-sparkle {
    opacity: 0.45;
  }

  .atm-shape {
    opacity: 0.32;
  }
}
</style>
