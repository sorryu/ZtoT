-- | 검사 공용: 수치 평가와 매끄러운 임의 식 생성기.
module TestUtil (eval, genSmooth) where

import Data.Maybe (fromMaybe)
import Data.Ratio ((%))
import Data.Text (Text)
import Data.Text qualified as T
import Expr
import Test.QuickCheck hiding (Fn)

-- | 수치 평가(검사 전용).
eval :: [(Text, Double)] -> Expr -> Double
eval env = go
  where
    go = \case
      Num r -> fromRational r
      Flt v _ -> read (T.unpack v)
      Const Pi -> pi
      Const E -> exp 1
      Sym s -> fromMaybe (error ("값 없는 기호: " <> T.unpack s)) (lookup s env)
      Add xs -> sum (map go xs)
      Mul xs -> product (map go xs)
      Pow b p -> go b ** go p
      Fn f x -> fn f (go x)
    fn = \case
      Exp -> exp
      Log -> log
      Sinh -> sinh
      Cosh -> cosh
      Tanh -> tanh
      LogGamma -> error "검사에서 쓰지 않음"
      Gamma -> error "검사에서 쓰지 않음"
      Digamma -> error "검사에서 쓰지 않음"
      Trigamma -> error "검사에서 쓰지 않음"

-- | 정의역 밖으로 잘 나가지 않는 매끄러운 식. 로그와 실수 지수의 밑은 양수 식만 받는다.
genSmooth :: Gen Expr
genSmooth = sized (go . min 12)
  where
    go :: Int -> Gen Expr
    go 0 = leaf
    go n =
      frequency
        [ (2, leaf),
          (2, Add <$> two (go (n `div` 2))),
          (2, Mul <$> two (go (n `div` 2))),
          (1, (\b k -> Pow b (Num k)) <$> go (n `div` 2) <*> elements [-2, -1, 2, 3]),
          (1, Pow <$> positive (n `div` 2) <*> go (n `div` 2)),
          (1, Pow <$> positive (n `div` 2) <*> elements [Num (1 % 2), Num (-(3 % 2)), Flt "0.25" Nothing]),
          (1, Fn Log <$> positive (n - 1)),
          (2, Fn <$> elements [Exp, Sinh, Cosh, Tanh] <*> scaled (n - 1))
        ]
    two g = (\a b -> [a, b]) <$> g <*> g
    -- 지수 함수가 넘치지 않게 인자를 줄인다.
    scaled n = (\x -> Mul [Num (1 % 2), x]) <$> go n
    positive n = oneof [Fn Exp <$> scaled n, (\x -> Add [Num 2, Fn Cosh x]) <$> scaled n, pure (Sym "x")]
    leaf =
      oneof
        [ pure (Sym "x"),
          pure (Sym "a"),
          pure (Const Pi),
          Num <$> elements [-3, -(1 % 2), 1, 2, 5 % 3],
          pure (Flt "0.5" (Just 15))
        ]
