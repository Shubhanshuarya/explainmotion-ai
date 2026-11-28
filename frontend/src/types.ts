export type MotionType = 'fade-in' | 'fade-out' | 'slide-in' | 'slide-out' | 'scale-in' | 'zoom-in' | 'zoom-out' | 'character-move' | 'arrow-move' | 'path-draw' | 'highlight' | 'emphasis' | 'pulse' | 'flow' | 'bounce' | 'float' | 'reveal' | 'rotate' | 'follow-path';
export type AnimationInstruction = {
  type: MotionType;
  duration: number;
  delay: number;
  direction: 'left' | 'right' | 'up' | 'down';
  distance: number;
  loop: boolean;
  startTime?: number | null;
  endTime?: number | null;
  easing?: 'linear' | 'ease-in' | 'ease-out' | 'ease-in-out';
  targetObjectId?: string | null;
};
export type AnimationPosition = { x: number; y: number };
export type AnimationSpec =
  | {
    action: 'move';
    startFrame: number;
    durationFrames: number;
    fromValue: AnimationPosition;
    toValue: AnimationPosition;
    easing?: 'linear' | 'ease-in' | 'ease-out' | 'ease-in-out';
    loop?: false;
  }
  | {
    action: 'scale' | 'rotate' | 'fade' | 'reveal' | 'draw';
    startFrame: number;
    durationFrames: number;
    fromValue: number;
    toValue: number;
    easing?: 'linear' | 'ease-in' | 'ease-out' | 'ease-in-out';
    loop?: false;
    path?: never;
  }
  | {
    action: 'pulse';
    startFrame: number;
    durationFrames: number;
    fromValue: number;
    toValue: number;
    easing?: 'linear' | 'ease-in' | 'ease-out' | 'ease-in-out';
    loop?: boolean;
    path?: never;
  }
  | {
    action: 'followPath';
    startFrame: number;
    durationFrames: number;
    path: AnimationPosition[];
    easing?: 'linear' | 'ease-in' | 'ease-out' | 'ease-in-out';
    loop?: false;
  };
export type MotionPlanAction = {
  id: string;
  elementId: string;
  action: 'move' | 'scale' | 'rotate' | 'fade' | 'reveal' | 'draw' | 'pulse' | 'followPath';
  startFrame: number;
  endFrame: number;
  durationFrames: number;
  startPosition: AnimationPosition | null;
  endPosition: AnimationPosition | null;
  fromValue: number | AnimationPosition | null;
  toValue: number | AnimationPosition | null;
  path: AnimationPosition[];
  easing: 'linear' | 'ease-in' | 'ease-out' | 'ease-in-out';
  dependencies: string[];
  narrationSync: { text: string; startFrame: number; endFrame: number } | null;
  loop: boolean;
};
export type MotionPlan = {
  fps: 24;
  durationFrames: number;
  elements: {
    id: string;
    label: string;
    kind: 'element' | 'connection';
    startPosition: AnimationPosition;
    endPosition: AnimationPosition;
  }[];
  actions: MotionPlanAction[];
  fallbackUsed: boolean;
  fallbackReason: 'invalid_llm_output' | 'llm_unavailable' | null;
};
export type CameraInstruction = {
  effect: 'none' | 'zoom-in' | 'zoom-out' | 'pan' | 'follow-object';
  startTime: number;
  endTime: number | null;
  startScale: number;
  endScale: number;
  direction: 'left' | 'right' | 'up' | 'down' | 'none';
  targetObjectId: string | null;
};
export type SubtitleSegment = { text: string; startTime: number; endTime: number };
export type WordTimestamp = { word: string; startTime: number; endTime: number };
export type LipSyncViseme = 'rest' | 'aa' | 'ee' | 'ih' | 'oh' | 'oo' | 'fv' | 'bmp';
export type CharacterExpression = 'neutral' | 'happy' | 'focused' | 'surprised' | 'concerned';
export type GestureEffect = 'none' | 'wave' | 'point' | 'nod' | 'shrug' | 'count' | 'emphasize';
export type CharacterAnimation = {
  gesture: GestureEffect;
  expression: CharacterExpression;
  lipSync: boolean;
  startTime: number;
  endTime: number | null;
  visemes: { viseme: LipSyncViseme; startTime: number; endTime: number }[];
};
export type SoundEffect = {
  id: string;
  label: string;
  assetUrl: string | null;
  startTime: number;
  volume: number;
  duration: number;
};
export type MusicTrack = {
  id: string;
  label: string;
  assetUrl: string | null;
  startTime: number;
  volume: number;
  loop: boolean;
};
export type ElementRole = 'actor' | 'transaction' | 'service' | 'data' | 'decision' | 'model' | 'output' | 'metric' | 'component';
export type ScenePosition = { x: number; y: number };
export type VisualType = 'user-flow' | 'architecture' | 'process-flow' | 'data-flow' | 'timeline' | 'comparison' | 'sequence-diagram' | 'summary';
export type VisualAssetStatus = 'disabled' | 'pending' | 'ready' | 'stale' | 'failed';
export type VisualAsset = { assetId: string; url: string; contentType: 'image/png'; animations: AnimationInstruction[] };
export type NarrationAudioStatus = 'disabled' | 'pending' | 'ready' | 'stale' | 'failed';
export type AlignmentStatus = 'estimated' | 'provider' | 'whisperx' | 'failed';
export type NarrationAudio = {
  sceneId: string;
  narrationText: string;
  voiceId: string;
  assetId: string | null;
  audioAssetUrl: string | null;
  audioDuration: number;
  wordTimestamps?: WordTimestamp[];
  alignmentStatus?: AlignmentStatus;
  generationStatus: NarrationAudioStatus;
  generationError: string | null;
};
export type NarrationVoice = { id: string; name: string };
export type NarrationVoiceOptions = { defaultVoice: string; voices: NarrationVoice[] };
export type SceneElement = {
  id: string;
  type: string;
  label: string;
  role: ElementRole;
  position?: ScenePosition | null;
  animations: AnimationInstruction[];
  animationSpec?: AnimationSpec[];
  pathData?: string | null;
};
export type SceneAnnotation = {
  id: string;
  text: string;
  position: ScenePosition;
  kind: 'note' | 'highlight' | 'warning';
  animations: AnimationInstruction[];
};
export type SceneConnection = {
  id: string;
  sourceId: string;
  targetId: string;
  label: string;
  pathData?: string | null;
  animationSpec?: AnimationSpec[];
  animations: AnimationInstruction[];
};
export type VisualLayer = {
  id: string;
  asset: string | null;
  type: 'background' | 'image' | 'particle' | 'svg' | 'text';
  zIndex: number;
  position?: ScenePosition | null;
  animations: AnimationInstruction[];
};
export type LessonTemplate = 'hook' | 'steps' | 'stage' | 'equation' | 'compare' | 'recap';
export type LessonItem = { id: string; label: string; detail: string; icon: string; side: 'left' | 'right' | null };
export type LessonKeyframe = { t: number; x: number; y: number };
export type LessonActor = { id: string; label: string; emoji: string; keyframes: LessonKeyframe[] };
export type LessonArrow = { id: string; actorId: string; dx: number; dy: number; label: string; start: number; end: number };
export type Lesson = {
  template: LessonTemplate;
  headline: string;
  subline: string;
  formula: string | null;
  explain: string;
  example: string;
  takeaway: string;
  items: LessonItem[];
  actors: LessonActor[];
  arrows: LessonArrow[];
};
export type OutlineScene = { id: string; title: string; goal: string; template: LessonTemplate };
export type Outline = {
  title: string;
  description: string;
  flowType: 'user-flow' | 'data-flow' | 'process-flow' | 'timeline' | 'comparison' | 'architecture' | 'sequence-diagram';
  scenes: OutlineScene[];
  resultId?: string | null;
  teachingLevel?: string;
  presenter?: string;
  setting?: string;
};
export type Scene = {
  id: string;
  order: number;
  title: string;
  narration: string;
  visualPrompt: string;
  visualType: VisualType;
  duration: number;
  animation: string;
  audioStart?: number | null;
  audioEnd?: number | null;
  background?: string | null;
  foregroundLayers?: VisualLayer[];
  decompositionStatus?: 'not-requested' | 'pending' | 'ready' | 'fallback' | 'failed';
  decompositionError?: string | null;
  characterAnimation?: CharacterAnimation;
  soundEffects?: SoundEffect[];
  musicTrack?: MusicTrack | null;
  camera?: CameraInstruction;
  subtitles?: SubtitleSegment[];
  transition: AnimationInstruction;
  elements: SceneElement[];
  motionPlan?: MotionPlan | null;
  connections: SceneConnection[];
  annotations: SceneAnnotation[];
  visualAsset: VisualAsset | null;
  imageGenerationStatus: VisualAssetStatus;
  imageGenerationError: string | null;
  narrationAudio: NarrationAudio | null;
  lesson?: Lesson | null;
  videoScript?: string | null;
};
export type Storyboard = { id: string; title: string; description: string; targetAudience: string; totalDuration: number; scenes: Scene[]; resultId?: string | null; teachingLevel?: string; presenter?: string; setting?: string };

export type ResultMeta = {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  audience: string;
  duration: number;
  status: 'planned' | 'ready';
  sceneCount: number;
  totalDuration?: number;
  hasVideo: boolean;
  videoCount?: number;
};
export type LoadedResult = {
  meta: ResultMeta;
  request: { sourceText: string; audience: string; duration: number };
  outline: Outline | null;
  storyboard: Storyboard | null;
  videos: Record<string, string>;
  presenterImage?: string | null;
  script?: MasterScript | null;
  fullScript?: FullScript | null;
  fullVideo?: FullVideoManifest | null;
  quiz?: Quiz | null;
  sceneMerged?: string | null;
};

export type SceneScript = { sceneId: string; title: string; clipSeconds: number; spokenScript: string; visualPrompt: string };
export type MasterScript = { overview: string; continuity: string; bible: string; scenes: SceneScript[]; generatedAt: string };
export type FullScript = {
  title: string;
  totalSeconds: number;
  overview: string;
  presenter: string;
  setting: string;
  continuity: string;
  bible: string;
  spokenScript: string;
  visualPrompt: string;
  generatedAt: string;
};
export type FullVideoPartResult = { part: number; url: string; clipSeconds: number; speechMatch: number | null; transcript: string | null };
export type FullVideoManifest = {
  quality: 'draft' | 'final';
  totalSeconds: number;
  generatedAt: string;
  parts: FullVideoPartResult[];
  presenterImage: string | null;
  joined?: boolean;
  warning?: string | null;
  callCount?: number;
  reusedParts?: number;
};

export type QuizQuestion = { id: string; question: string; options: string[]; answerIndex: number; explanation: string; sceneId: string | null };
export type Quiz = { title: string; questions: QuizQuestion[]; generatedAt: string };
