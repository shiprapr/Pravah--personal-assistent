import { useEffect, useRef, useState } from 'react';
import { Track, type LocalAudioTrack, type RemoteAudioTrack } from 'livekit-client';
import { useAgent, useSessionContext } from '@livekit/components-react';
import { WaterScene, type BallState } from '../water/WaterScene';
import { TrackBands } from '../audio';
import type { Theme } from '../App';

/**
 * The full-screen background: deep-sea video + water ball (WebGL).
 * React only passes in state changes; the animation itself runs in WaterScene's own loop.
 */
export function Stage({ layout, theme }: { layout: 'welcome' | 'call' | 'chat'; theme: Theme }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const sceneRef = useRef<WaterScene | null>(null);
  const [webglFailed, setWebglFailed] = useState(false);

  const session = useSessionContext();
  const agent = useAgent();

  // create the scene once
  useEffect(() => {
    const canvas = canvasRef.current!;
    const video = videoRef.current!;
    let scene: WaterScene;
    try {
      scene = new WaterScene(canvas, video);
    } catch (e) {
      console.error('WebGL not available', e);
      setWebglFailed(true);
      return;
    }
    sceneRef.current = scene;
    const refit = () => scene.refit();
    video.addEventListener('loadedmetadata', refit);
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) video.pause();
    else void video.play().catch(() => {}); // muted autoplay is allowed; ignore if blocked
    scene.start();
    return () => {
      video.removeEventListener('loadedmetadata', refit);
      scene.dispose();
      sceneRef.current = null;
    };
  }, []);

  // agent state -> ball behaviour
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    const s = session.isConnected ? agent.state : 'off';
    scene.state = (['disconnected', 'failed', 'pre-connect-buffering'].includes(s) ? 'idle' : s) as BallState;
  }, [agent.state, session.isConnected]);

  // Pravah's voice track -> tides and splashes
  const agentTrack = agent.microphoneTrack?.publication?.track;
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene || !agentTrack || agentTrack.kind !== Track.Kind.Audio) return;
    const bands = new TrackBands(agentTrack as RemoteAudioTrack);
    scene.agentBands = bands.read;
    return () => {
      scene.agentBands = () => null;
      bands.dispose();
    };
  }, [agentTrack]);

  // your microphone -> small ripples while Pravah listens
  const micTrack = session.local.microphoneTrack?.publication?.track;
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene || !micTrack) return;
    const bands = new TrackBands(micTrack as LocalAudioTrack);
    scene.micBands = bands.read;
    return () => {
      scene.micBands = () => null;
      bands.dispose();
    };
  }, [micTrack]);

  useEffect(() => {
    sceneRef.current?.setLayout(layout);
  }, [layout]);
  useEffect(() => {
    sceneRef.current?.setBrightness(theme === 'shallow' ? 1.45 : 1);
  }, [theme]);

  return (
    <div className="stage" aria-hidden="true">
      <video
        ref={videoRef}
        className={webglFailed ? 'bg-video visible' : 'bg-video'}
        muted
        loop
        playsInline
        autoPlay
        preload="auto"
        poster="/media/deep-sea-poster.jpg"
      >
        <source src="/media/deep-sea.webm" type="video/webm" />
        <source src="/media/deep-sea.mp4" type="video/mp4" />
      </video>
      <canvas ref={canvasRef} className="ball-canvas" />
      {webglFailed && <div className="ball-fallback" />}
      <div className="vignette" />
    </div>
  );
}
