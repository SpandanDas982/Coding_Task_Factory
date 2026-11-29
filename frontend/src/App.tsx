
import CircularCarousel from '@/components/HeroCarousel';
import './App.css'

const items = [
  { src: 'OIF.webp', alt: 'Mist drifting through a valley', title: 'Valley', subtitle: 'Landscape' },
  { src: 'OIP (1).webp', alt: 'A studio portrait', title: 'Portrait', subtitle: 'Studio' },
  { src: 'OIP (2).webp', alt: 'Glass towers from street level', title: 'Towers', subtitle: 'Architecture' },
  { src: 'OIP.webp', alt: 'Glass towers from street level', title: 'Towers', subtitle: 'Architecture' },
  { src: 'th.webp', alt: 'Glass towers from street level', title: 'Towers', subtitle: 'Architecture' },
  { src: 'OIF.webp', alt: 'Mist drifting through a valley', title: 'Valley', subtitle: 'Landscape' },
  { src: 'OIP (1).webp', alt: 'A studio portrait', title: 'Portrait', subtitle: 'Studio' },
  { src: 'OIP (2).webp', alt: 'Glass towers from street level', title: 'Towers', subtitle: 'Architecture' },
  { src: 'OIP.webp', alt: 'Glass towers from street level', title: 'Towers', subtitle: 'Architecture' },
  { src: 'th.webp', alt: 'Glass towers from street level', title: 'Towers', subtitle: 'Architecture' },

];
import FlexCarousel from '@/components/NewCarousel';

function App() {

  return (
    <div className="min-h-dvh w-full">
      <div className='w-full h-dvh max-h-dvh overflow-hidden relative'>
        <div className="w-[120vh] sm:w-[210vh] h-[45dvh] sm:h-[120dvh] top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 rotate-60 sm:rotate-43 absolute">
          <CircularCarousel
            items={items}
            preset="panorama"
            intro="rise"
            cardWidth={180} //NOTE: use js to adjust the card sidex and depth of the cards
            aspectRatio={0.80}
            speed={14}
            captions={false}
            gap={5}
            tilt={0}
            curve={.80}
            perspective={1600}
            autoplay="drift"
            interval={3}
            direction="left"
            momentum={0.6}
            snap
            pauseOnHover
            focusOnClick
            draggable
            parallax={1}
            stretch={1}
            depthFade={0.45}
            innerShade={0.6}
            cornerRadius={0}
          />
        </div>
      </div>

      <div
        style={{
          width: '100%',
          height: '100dvh',
          position: 'relative',
        }}
        className='flex items-center justify-center'
      >
        <div className="h-[30dvh] sm:h-[100dvh] w-screen">
          <FlexCarousel
            items={items}
            preset="roll"
            intro="rise"
            cardHeight={0.90}
            gap={10}
            bend={.7}
            squeeze={0}
            radius={0}
            fit="portrait"
            dispersion={0.9}
            liquid={.8}
            followCursor={false}
            focusOnClick
            captions={false}
            autoplay={true}
            captureWheel={false}
          />
        </div>

      </div>

    </div>
  )
}

export default App
