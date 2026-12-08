import React from 'react';
import { Compass, Scale, Search, Shield, Sparkles } from 'lucide-react';
import { DEFAULT_AGENT_PROFILES } from '../config/agents';
import { AgentProfile, AgentRole } from '../types/synapse';

interface AgentAvatarProps {
  role: string;
  profiles: Record<AgentRole, AgentProfile>;
  size?: number;
}

export const AgentAvatar: React.FC<AgentAvatarProps> = ({
  role,
  profiles,
  size = 26,
}) => {
  const profile =
    role in profiles
      ? profiles[role as AgentRole]
      : DEFAULT_AGENT_PROFILES.strategist;

  const iconSize = Math.max(11, Math.round(size * 0.48));

  const renderIcon = () => {
    switch (role) {
      case 'strategist':
        return <Compass size={iconSize} />;
      case 'innovator':
        return <Sparkles size={iconSize} />;
      case 'researcher':
        return <Search size={iconSize} />;
      case 'critic':
        return <Shield size={iconSize} />;
      case 'judge':
        return <Scale size={iconSize} />;
      default:
        return <Compass size={iconSize} />;
    }
  };

  return (
    <div
      title={`${profile.displayName} · ${profile.title}`}
      style={{
        width: size,
        height: size,
        borderRadius: 999,
        flexShrink: 0,
        background: `${profile.accentHex}16`,
        border: `1px solid ${profile.accentHex}55`,
        color: profile.accentHex,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        boxShadow: `0 0 10px ${profile.accentHex}18`,
      }}
    >
      {renderIcon()}
    </div>
  );
};
