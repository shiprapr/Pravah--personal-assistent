import { useSessionContext, useStartAudio } from '@livekit/components-react';
import { SpeakerIcon } from './icons';

/**
 * Browsers block sound until the user clicks something. If that happens, this bubble
 * appears; clicking it lets Pravah's voice play. It hides itself when audio is allowed.
 */
export function StartAudioButton() {
  const { room } = useSessionContext();
  const { mergedProps } = useStartAudio({ room, props: { className: 'bubble pill start-audio' } });
  return (
    <button {...mergedProps}>
      <SpeakerIcon /> Tap to hear Pravah
    </button>
  );
}
