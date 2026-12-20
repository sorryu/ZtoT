-- | 표시용 식 고르기. compute @engine._display_forms@·@_display@와 같은 동작:
-- 정리한 꼴 여러 개 중 LaTeX가 가장 짧은 것을 고르고, F·S는 정리한 ln Z·U로 조립한다.
module Display
  ( Shown (..),
    best,
    displayForms,
    render,
    maxSize,
  )
where

import Data.List (minimumBy)
import Data.Ord (comparing)
import Data.Set qualified as Set
import Data.Text (Text)
import Data.Text qualified as T
import Diff (beta, diff)
import Expr
import Latex (latex)
import Simplify

-- | 표시용 F·U·S·C_V(β로 쓴 식 트리).
data Shown = Shown
  { sF :: Expr,
    sU :: Expr,
    sS :: Expr,
    sCv :: Expr
  }
  deriving (Eq, Show)

-- | 이보다 노드가 많은 식은 정규형만 쓴다(compute의 @count_ops > 80@과 같은 취지).
maxSize :: Int
maxSize = 300

-- | 후보 중 LaTeX가 가장 짧은 꼴. 같은 길이면 앞의 후보.
best :: Expr -> Expr
best e
  | size c0 > maxSize = refold c0
  | otherwise = shortest (dedup candidates)
  where
    c0 = canon e
    h = hyper c0
    e2h = expToHyper c0
    bases = [c0, h, posExp c0, posExp h, e2h, hyper e2h, canon (expandLog c0)]
    candidates = concat [[refold b, refold (logCombine b)] | b <- bases]

shortest :: [Expr] -> Expr
shortest = minimumBy (comparing (T.length . latex))

dedup :: [Expr] -> [Expr]
dedup = go Set.empty
  where
    go _ [] = []
    go seen (x : xs)
      | Set.member x seen = go seen xs
      | otherwise = x : go (Set.insert x seen) xs

-- | 표시용 식. 정리한 ln Z·U로 F = −ln Z/β, S = βU + ln Z를 조립하고,
-- C_V는 그대로 정리한 꼴과 정리한 U를 다시 미분한 꼴 중 짧은 것.
displayForms :: Expr -> Expr -> Expr -> Shown
displayForms lnZ u cv =
  let b = Sym beta
      lnZd = best lnZ
      ud = best u
      cvAlt = either (const []) (\du -> [best (Mul [Num (-1), Pow b (Num 2), du])]) (diff beta ud)
   in Shown
        { sF = best (Mul [Num (-1), lnZd, Pow b (Num (-1))]),
          sU = ud,
          sS = best (Add [Mul [b, ud], lnZd]),
          sCv = shortest (best cv : cvAlt)
        }

-- | LaTeX. 온도 변수가 @T@이면 β를 1/T로 바꿔 쓴다.
render :: Text -> Expr -> Text
render temp e
  | temp == "T" = latex (refold (canon (subst beta (Pow (Sym "T") (Num (-1))) e)))
  | otherwise = latex e
