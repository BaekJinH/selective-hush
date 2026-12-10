import { mapCategoryScores } from './index';

/** The fast preview's gunfire rule also includes the model's barrage and artillery labels. */
export function fastCategoryScores(categories: { index: number; score: number }[]) {
  const scores = mapCategoryScores(categories);
  for (const category of categories) {
    if (category.index === 423 || category.index === 424) {
      scores.gunshot = Math.max(scores.gunshot, category.score);
    }
  }
  return scores;
}
