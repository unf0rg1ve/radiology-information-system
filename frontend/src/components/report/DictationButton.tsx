import React, { useEffect } from 'react';
import { Button, Tooltip, message } from 'antd';
import { AudioOutlined, AudioMutedOutlined } from '@ant-design/icons';
import { useSpeechRecognition } from '../../hooks/useSpeechRecognition';

interface DictationButtonProps {
  onTranscriptReady: (text: string) => void;
  disabled?: boolean;
}

export const DictationButton: React.FC<DictationButtonProps> = ({
  onTranscriptReady,
  disabled,
}) => {
  const {
    isListening,
    transcript,
    interimTranscript,
    supported,
    error,
    startListening,
    stopListening,
  } = useSpeechRecognition();

  useEffect(() => {
    if (!isListening && transcript) {
      onTranscriptReady(transcript);
    }
  }, [isListening, transcript]);

  useEffect(() => {
    if (error) {
      message.error('Ошибка микрофона: ' + error);
    }
  }, [error]);

  if (!supported) {
    return (
      <Tooltip title="Голосовой ввод доступен только в Chrome">
        <Button icon={<AudioMutedOutlined />} disabled>
          Диктовка
        </Button>
      </Tooltip>
    );
  }

  return (
    <Tooltip title={isListening ? 'Остановить запись' : 'Начать диктовку'}>
      <Button
        icon={isListening ? <AudioOutlined style={{ color: '#ff4d4f' }} /> : <AudioOutlined />}
        onClick={isListening ? stopListening : startListening}
        disabled={disabled}
        type={isListening ? 'primary' : 'default'}
        danger={isListening}
      >
        {isListening ? 'Запись...' : 'Диктовка'}
        {interimTranscript && (
          <span style={{ marginLeft: 8, fontStyle: 'italic', opacity: 0.7, fontSize: 12 }}>
            {interimTranscript}
          </span>
        )}
      </Button>
    </Tooltip>
  );
};
