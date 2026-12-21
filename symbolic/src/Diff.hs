-- | 식 트리의 기호 미분과, 미분 직후의 최소 정리.
--
-- 정리는 0·1 제거, 숫자끼리 계산, 같은 연산(합·곱) 펼치기만 한다. 본격 정리(항 묶기,
-- 지수 합치기, 규칙 기반 변형)는 E4의 @Simplify@에서 한다.
module Diff
  ( DiffError (..),
    Derived (..),
    diff,
    dependsOn,
    tidy,
    deriveThermo,
    beta,
  )
where

import Data.Ratio (denominator, numerator)
import Data.Text (Text)
import Expr

-- | 미분할 수 없는 식. 메시지는 사용자에게 그대로 보여도 되는 문장이다.
newtype DiffError = Unsupported Text
  deriving (Eq, Show)

-- | ln Z에서 유도한 F·U·S·C_V. 정의는 compute @engine.derive()@와 같다.
data Derived = Derived
  { dF :: Expr,
    dU :: Expr,
    dS :: Expr,
    dCv :: Expr
  }
  deriving (Eq, Show)

-- | 역온도 기호. compute가 온도 변수를 모두 @beta@로 바꿔 넘긴다.
beta :: Text
beta = "beta"

-- | u = −∂lnZ/∂β, f = −lnZ/β, s = β(u − f), cv = −β²∂u/∂β.
deriveThermo :: Expr -> Either DiffError Derived
deriveThermo lnZ = do
  dlnZ <- diff beta lnZ
  let b = Sym beta
      u = tidy (Mul [Num (-1), dlnZ])
      f = tidy (Mul [Num (-1), lnZ, Pow b (Num (-1))])
      s = tidy (Mul [b, Add [u, Mul [Num (-1), f]]])
  du <- diff beta u
  let cv = tidy (Mul [Num (-1), Pow b (Num 2), du])
  pure Derived {dF = f, dU = u, dS = s, dCv = cv}

-- | 식이 그 기호를 포함하는지.
dependsOn :: Text -> Expr -> Bool
dependsOn v = \case
  Sym s -> s == v
  Add xs -> any (dependsOn v) xs
  Mul xs -> any (dependsOn v) xs
  Pow b e -> dependsOn v b || dependsOn v e
  Fn _ x -> dependsOn v x
  Num _ -> False
  Flt _ _ -> False
  Const _ -> False

-- | 기호 이름으로 미분하고 최소 정리한다.
diff :: Text -> Expr -> Either DiffError Expr
diff v = fmap tidy . go
  where
    go e | not (dependsOn v e) = Right (Num 0)
    go e = case e of
      -- 여기까지 왔으면 기호는 v 자신이다.
      Sym _ -> Right (Num 1)
      Add xs -> Add <$> traverse go xs
      -- 곱의 법칙. 변수를 포함하는 인수만 미분한다.
      Mul xs ->
        Add
          <$> sequence
            [ (\d -> Mul (d : others)) <$> go x
            | (x, others) <- picks xs,
              dependsOn v x
            ]
      Pow b p
        | not (dependsOn v p) -> (\db -> Mul [p, Pow b (Add [p, Num (-1)]), db]) <$> go b
        | not (dependsOn v b) -> (\dp -> Mul [Pow b p, logOf b, dp]) <$> go p
        | otherwise -> do
            -- d(b^p) = b^p (p' ln b + p b'/b)
            db <- go b
            dp <- go p
            pure (Mul [Pow b p, Add [Mul [dp, logOf b], Mul [p, db, Pow b (Num (-1))]]])
      Fn f x -> do
        outer <- fnDeriv f x
        dx <- go x
        pure (Mul [outer, dx])
      -- 상수는 위의 dependsOn에서 걸러진다.
      _ -> Right (Num 0)

    logOf (Const E) = Num 1
    logOf b = Fn Log b

-- | 1항 함수의 도함수 f'(x).
fnDeriv :: Fn -> Expr -> Either DiffError Expr
fnDeriv f x = case f of
  Exp -> Right (Fn Exp x)
  Log -> Right (Pow x (Num (-1)))
  Sinh -> Right (Fn Cosh x)
  Cosh -> Right (Fn Sinh x)
  Tanh -> Right (Add [Num 1, Mul [Num (-1), Pow (Fn Tanh x) (Num 2)]])
  -- 디감마 함수가 스키마에 없다. 지금 계승은 입자 수(온도와 무관)에만 붙으므로 여기 오지 않는다.
  LogGamma -> Left (Unsupported "온도에 의존하는 계승·감마 함수는 미분할 수 없습니다.")
  Gamma -> Left (Unsupported "온도에 의존하는 계승·감마 함수는 미분할 수 없습니다.")

-- | 각 원소와 나머지 원소들.
picks :: [a] -> [(a, [a])]
picks xs = [(x, before <> after) | (before, x : after) <- [splitAt i xs | i <- [0 .. length xs - 1]]]

-- | 최소 정리(아래에서 위로). 값은 바꾸지 않는다.
tidy :: Expr -> Expr
tidy = \case
  Add xs -> mkAdd (map tidy xs)
  Mul xs -> mkMul (map tidy xs)
  Pow b p -> mkPow (tidy b) (tidy p)
  Fn f x -> mkFn f (tidy x)
  e -> e

mkAdd :: [Expr] -> Expr
mkAdd xs =
  let flat = concatMap (\case Add ys -> ys; y -> [y]) xs
      c = sum [r | Num r <- flat]
      rest = filter (not . isNum) flat
   in collect Add (Num 0) ([Num c | c /= 0] <> rest)

mkMul :: [Expr] -> Expr
mkMul xs =
  let flat = concatMap (\case Mul ys -> ys; y -> [y]) xs
      c = product [r | Num r <- flat]
      rest = filter (not . isNum) flat
   in if c == 0 then Num 0 else collect Mul (Num 1) ([Num c | c /= 1] <> rest)

-- | 인자가 없으면 단위원, 하나면 그 인자, 둘 이상이면 n항 노드.
collect :: ([Expr] -> Expr) -> Expr -> [Expr] -> Expr
collect node unit = \case
  [] -> unit
  [x] -> x
  xs -> node xs

-- | 정수 거듭제곱을 계산할 지수 상한. 큰 수를 만들지 않게 한다.
maxIntPow :: Integer
maxIntPow = 64

mkPow :: Expr -> Expr -> Expr
mkPow b p = case (b, p) of
  (_, Num 1) -> b
  (_, Num 0) -> Num 1
  (Num 1, _) -> Num 1
  (Num r, Num n)
    | denominator n == 1,
      abs (numerator n) <= maxIntPow,
      r /= 0 || n > 0 ->
        Num (r ^^ numerator n)
  _ -> Pow b p

mkFn :: Fn -> Expr -> Expr
mkFn f x = case (f, x) of
  (Exp, Num 0) -> Num 1
  (Log, Num 1) -> Num 0
  (Sinh, Num 0) -> Num 0
  (Cosh, Num 0) -> Num 1
  (Tanh, Num 0) -> Num 0
  _ -> Fn f x

isNum :: Expr -> Bool
isNum = \case
  Num _ -> True
  _ -> False
