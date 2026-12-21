import { useEffect, useState } from 'react';
import { TokenSource } from 'livekit-client';
import { RoomAudioRenderer, SessionProvider, useAgent, useSession } from '@livekit/components-react';
import { Stage } from './components/Stage';
import { Welcome } from './components/Welcome';
import { SessionView } from './components/SessionView';
import { StartAudioButton } from './components/StartAudioButton';
import { ToastProvider, useToast } from './components/Toasts';
import { TopBar } from './components/TopBar';

// The Python server (src/web_server.py) makes the token and dispatches the "pravah" agent.
const tokenSource = TokenSource.endpoint('/api/token');
const AGENT_NAME = 'pravah';

export type Theme = 'deep' | 'shallow';

export function App() {
  const session = useSession(tokenSource, { agentName: AGENT_NAME });
  const [chatOpen, setChatOpen] = useState(false);
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('pravah-theme') as Theme) || 'deep');

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('pravah-theme', theme);
  }, [theme]);

  useEffect(() => {
    if (!session.isConnected) setChatOpen(false);
  }, [session.isConnected]);

  return (
    <SessionProvider session={session}>
      <ToastProvider>
        <RoomAudioRenderer room={session.room} />
        <Stage layout={!session.isConnected ? 'welcome' : chatOpen ? 'chat' : 'call'} theme={theme} />
        <AgentFailureToasts />
        <main className="app">
          <TopBar theme={theme} onThemeChange={setTheme} />
          {session.isConnected ? (
            <SessionView chatOpen={chatOpen} onChatOpenChange={setChatOpen} />
          ) : (
            <Welcome />
          )}
        </main>
        <StartAudioButton />
      </ToastProvider>
    </SessionProvider>
  );
}

/** Same as the starter's useAgentErrors: if the agent never joins, say why and end the call. */
function AgentFailureToasts() {
  const agent = useAgent();
  const toast = useToast();
  useEffect(() => {
    if (agent.state === 'failed') {
      const reasons = agent.failureReasons ?? [];
      toast({
        title: 'Pravah did not join',
        body:
          (reasons.join(' ') || 'The agent did not answer.') +
          ' Is the agent running (uv run src/agent.py dev)?',
        kind: 'error',
      });
    }
  }, [agent.state]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}
