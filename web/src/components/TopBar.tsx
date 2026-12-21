import { useAgent, useSessionContext } from '@livekit/components-react';
import type { Theme } from '../App';
import { MoonIcon, SunIcon, WaveLogo } from './icons';

/**
 * Header: name on the left; on the right the live chips (connection, who is speaking,
 * last reply latency) and the theme toggle. The chips read attributes the agent publishes:
 *   pravah.speaker     "owner" | "guest"   (from voice ID)
 *   pravah.latency_ms  "830"               (end-of-speech to first audio of the last reply)
 */
export function TopBar({ theme, onThemeChange }: { theme: Theme; onThemeChange: (t: Theme) => void }) {
  const session = useSessionContext();
  const agent = useAgent();
  const speaker = agent.attributes?.['pravah.speaker'];
  const latency = Number(agent.attributes?.['pravah.latency_ms']);

  return (
    <header className="topbar">
      <div className="brand">
        <WaveLogo />
        <span>Pravah</span>
      </div>
      <div className="chips">
        {session.isConnected && (
          <span className={`chip glass ${agent.isConnected ? 'ok' : 'wait'}`}>
            <i className="dot" />
            {agent.isConnected ? 'Connected' : 'Waiting for Pravah'}
          </span>
        )}
        {session.isConnected && speaker && (
          <span className={`chip glass ${speaker === 'guest' ? 'guest' : 'owner'}`} title="Who Pravah thinks is speaking (voice ID)">
            {speaker === 'guest' ? 'Guest voice' : 'Owner voice'}
          </span>
        )}
        {session.isConnected && Number.isFinite(latency) && latency > 0 && (
          <span className="chip glass" title="Time from the end of your sentence to Pravah's first sound">
            {(latency / 1000).toFixed(2)} s
          </span>
        )}
        <button
          className="bubble icon small"
          onClick={() => onThemeChange(theme === 'deep' ? 'shallow' : 'deep')}
          aria-label={theme === 'deep' ? 'Switch to shallow (brighter) theme' : 'Switch to deep (darker) theme'}
          title={theme === 'deep' ? 'Shallow water' : 'Deep sea'}
        >
          {theme === 'deep' ? <SunIcon /> : <MoonIcon />}
        </button>
      </div>
    </header>
  );
}
