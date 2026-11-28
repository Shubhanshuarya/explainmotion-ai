import { Composition, registerRoot } from 'remotion';
import {
  getStoryboardDurationInFrames,
  REMOTION_FPS,
  REMOTION_HEIGHT,
  REMOTION_WIDTH,
  RemotionStoryboard,
} from '../RemotionStoryboard';
import { clientServerTestStoryboard } from '../clientServerTestComposition';
import type { RemotionStoryboardProps } from '../RemotionStoryboard';

function RemotionRoot() {
  const defaultProps: RemotionStoryboardProps = {
    storyboard: clientServerTestStoryboard,
    includeAudio: true,
  };
  return (
    <>
      <Composition
        id="ExplainMotionStoryboard"
        component={RemotionStoryboard}
        width={REMOTION_WIDTH}
        height={REMOTION_HEIGHT}
        fps={REMOTION_FPS}
        durationInFrames={getStoryboardDurationInFrames(defaultProps.storyboard)}
        defaultProps={defaultProps}
        calculateMetadata={({ props }) => ({
          durationInFrames: getStoryboardDurationInFrames(props.storyboard),
        })}
      />
      <Composition
        id="ClientServerAnimationTest"
        component={RemotionStoryboard}
        width={REMOTION_WIDTH}
        height={REMOTION_HEIGHT}
        fps={REMOTION_FPS}
        durationInFrames={getStoryboardDurationInFrames(clientServerTestStoryboard)}
        defaultProps={{ storyboard: clientServerTestStoryboard }}
        calculateMetadata={({ props }) => ({
          durationInFrames: getStoryboardDurationInFrames(props.storyboard),
        })}
      />
    </>
  );
}

registerRoot(RemotionRoot);
