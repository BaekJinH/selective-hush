import { AudioClassifier, FilesetResolver } from '@mediapipe/tasks-audio';
import { mapCategoryScores, topFamilyFromCategories, SAMPLE_RATE, WINDOW_MS, WINDOW_SAMPLES } from './index';
import type { Detector } from './index';
import { fastCategoryScores } from './fast-categories';

/** The SDK's Web API accepts clips. WindowStream supplies the streaming hop. */
export async function createBrowserDetector(): Promise<Detector> {
  const assets = new URL('/assets/models/', self.location.href);
  const files = await FilesetResolver.forAudioTasks(new URL('wasm/', assets).href.replace(/\/$/, ''));
  const classifier = await AudioClassifier.createFromOptions(files, {
    baseOptions: { modelAssetPath: new URL('yamnet.tflite', assets).href },
    scoreThreshold: 0
  });
  return {
    classify(frames16k, tEndMs = WINDOW_MS) {
      if (frames16k.length !== WINDOW_SAMPLES) throw new Error('Expected 15600 samples at 16 kHz');
      const results = classifier.classify(frames16k, SAMPLE_RATE);
      const head = results[0]?.classifications[0];
      if (results.length !== 1 || !head) throw new Error('Invalid YAMNet classification result');
      FAST_PREVIEW: if (head.categories.length) {
        return {
          tStartMs: tEndMs - WINDOW_MS, tEndMs,
          scores: fastCategoryScores(head.categories),
          topFamily: topFamilyFromCategories(head.categories),
          extraHits: head.categories.filter(category => category.score >= 0.45).map(category => category.index),
        };
      }
      return {
        tStartMs: tEndMs - WINDOW_MS, tEndMs,
        scores: mapCategoryScores(head.categories),
        topFamily: topFamilyFromCategories(head.categories),
      };
    }
  };
}
