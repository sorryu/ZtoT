-- | 식 정리. 정규형('canon')과, 표시용 후보를 만드는 변형들.
--
-- 모든 변형은 값을 바꾸지 않는다(기호가 양수이고 로그·실수 지수의 밑이 양수인 범위에서).
-- 어느 꼴을 보여 줄지는 "Display"가 후보들의 LaTeX 길이로 고른다.
module Simplify
  ( canon,
    hyper,
    refold,
    posExp,
    expToHyper,
    logCombine,
    expandLog,
    size,
    isNegative,
    negateE,
    splitCoef,
    subst,
  )
where

import Data.Either (lefts, rights)
import Data.List (sortOn)
import Data.Map.Strict qualified as Map
import Data.Maybe (catMaybes, fromMaybe)
import Data.Ratio (denominator, numerator)
import Data.Text (Text)
import Expr

-- ---------------------------------------------------------------- 정규형

-- | 정규형(아래에서 위로): 합·곱 펼치기, 숫자 계산, 같은 항 묶기(유리수 계수 합치기),
-- 같은 밑의 지수 합치기(@e^a·e^b = e^{a+b}@), 항 정렬, 기본 규칙
-- (@log(e^x) = x@, @e^{log x} = x@, @e^{c·log x} = x^c@, 쌍곡선 함수의 홀짝성).
canon :: Expr -> Expr
canon = \case
  Add xs -> mkAdd (map canon xs)
  Mul xs -> mkMul (map canon xs)
  Pow b p -> mkPow (canon b) (canon p)
  Fn f x -> mkFn f (canon x)
  e -> e

-- | 정규형 항들의 합.
mkAdd :: [Expr] -> Expr
mkAdd xs =
  let flat = concatMap (\case Add ys -> ys; y -> [y]) xs
      c = sum [r | Num r <- flat]
      grouped = Map.fromListWith (+) [splitCoef t | t <- flat, not (isNum t)]
      terms = [withCoef k r | (r, k) <- Map.toList grouped, k /= 0]
   in collect Add (Num 0) (terms <> [Num c | c /= 0])

-- | 정규형 인수들의 곱.
mkMul :: [Expr] -> Expr
mkMul = mulFuel (8 :: Int)
  where
    mulFuel fuel xs =
      let flat = flatMul xs
          c = product [r | Num r <- flat]
          groups = Map.fromListWith (flip (<>)) [(b, [e]) | f <- flat, not (isNum f), let (b, e) = baseExp f]
          rebuilt = [mkPow b (mkAdd es) | (b, es) <- Map.toList groups]
          flat2 = flatMul rebuilt
          c2 = c * product [r | Num r <- flat2]
          rest = filter (not . isNum) flat2
       in if c2 == 0
            then Num 0
            else
              if fuel > 0 && any isMul rebuilt
                then mulFuel (fuel - 1) (Num c2 : rest)
                else finish c2 (sortOn mulKey rest)
    -- SymPy처럼 숫자 × 합 하나는 펼치고, 항이 모두 음수인 합은 부호를 계수로 뺀다.
    finish c = \case
      [Add ts] | c /= 1 -> mkAdd [mkMul [Num c, t] | t <- ts]
      fs
        | (before, Add ts : after) <- break isAdd fs,
          all isNegative ts ->
            finish (negate c) (sortOn mulKey (before <> [mkAdd (map negateE ts)] <> after))
        | otherwise -> collect Mul (Num 1) ([Num c | c /= 1] <> fs)
    isAdd = \case Add _ -> True; _ -> False
    flatMul = concatMap (\case Mul ys -> ys; y -> [y])
    isMul = \case Mul _ -> True; _ -> False

-- | 곱의 인수를 밑과 지수로. @e^a@는 밑 'E'.
baseExp :: Expr -> (Expr, Expr)
baseExp = \case
  Pow b e -> (b, e)
  Fn Exp a -> (Const E, a)
  x -> (x, Num 1)

-- | 곱 안의 순서: 숫자, 상수, 기호(이름순), 함수, 그 밖.
mulKey :: Expr -> (Int, Expr)
mulKey f =
  let (b, _) = baseExp f
      rank = case b of
        Num _ -> 0
        Flt _ _ -> 0
        Const Pi -> 1
        Sym _ -> 2
        Const E -> 3
        Fn _ _ -> 3
        Pow _ _ -> 4
        Mul _ -> 5
        Add _ -> 6
   in (rank, b)

-- | 정수 거듭제곱을 계산할 지수 상한. 큰 수를 만들지 않게 한다.
maxIntPow :: Integer
maxIntPow = 64

mkPow :: Expr -> Expr -> Expr
mkPow b p = case (b, p) of
  (_, Num 0) -> Num 1
  (_, Num 1) -> b
  (Num 1, _) -> Num 1
  (Num r, Num n)
    | isInt n,
      abs (numerator n) <= maxIntPow,
      r /= 0 || n > 0 ->
        Num (r ^^ numerator n)
  (Const E, _) -> mkFn Exp p
  (Fn Exp a, _) -> mkFn Exp (mkMul [a, p])
  (Pow b' e', Num n) | isInt n -> mkPow b' (mkMul [e', p])
  (Mul xs, Num n) | isInt n -> mkMul [mkPow x p | x <- xs]
  _ -> Pow b p

mkFn :: Fn -> Expr -> Expr
mkFn f x = case (f, x) of
  (Exp, Num 0) -> Num 1
  (Exp, Fn Log y) -> y
  (Exp, _)
    | (logs@(_ : _), rest) <- splitLogs (addTerms x) ->
        mkMul (mkFn Exp (mkAdd rest) : [mkPow y (Num c) | (y, c) <- logs])
  (Log, Num 1) -> Num 0
  (Log, Const E) -> Num 1
  (Log, Fn Exp y) -> y
  (Sinh, Num 0) -> Num 0
  (Cosh, Num 0) -> Num 1
  (Tanh, Num 0) -> Num 0
  (Sinh, _) | isNegative x -> mkMul [Num (-1), Fn Sinh (negateE x)]
  (Tanh, _) | isNegative x -> mkMul [Num (-1), Fn Tanh (negateE x)]
  (Cosh, _) | isNegative x -> Fn Cosh (negateE x)
  _ -> Fn f x
  where
    splitLogs ts =
      let one t = case splitCoef t of
            (Fn Log y, c) -> Left (y, c)
            _ -> Right t
          parts = map one ts
       in (lefts parts, rights parts)

-- | 항을 (계수 뺀 나머지, 유리수 계수)로. 정규형 곱은 숫자가 맨 앞이다.
splitCoef :: Expr -> (Expr, Rational)
splitCoef = \case
  Mul (Num c : ys) -> (collect Mul (Num 1) ys, c)
  t -> (t, 1)

withCoef :: Rational -> Expr -> Expr
withCoef k rest
  | k == 1 = rest
  | otherwise = case rest of
      Mul ys -> Mul (Num k : ys)
      Num r -> Num (k * r)
      _ -> Mul [Num k, rest]

-- | 계수가 음수인 항인지.
isNegative :: Expr -> Bool
isNegative = \case
  Num r -> r < 0
  Mul (Num r : _) -> r < 0
  _ -> False

negateE :: Expr -> Expr
negateE x = mkMul [Num (-1), x]

-- ---------------------------------------------------------------- 쌍곡선 함수

-- | @tanh@를 @sinh/cosh@로 풀고, 합마다 통분해 @cosh² − sinh² = 1@로 줄인 뒤 약분한다.
-- 결과는 정규형이고, @tanh@로 다시 접으려면 'refold'.
hyper :: Expr -> Expr
hyper = go . canon . untanh
  where
    go = \case
      Add xs ->
        let a = mkAdd (map go xs)
            t = fromMaybe a (together a)
         in if size t < size a then t else a
      Mul xs -> mkMul (map go xs)
      Pow b p -> mkPow (go b) (go p)
      Fn f x -> mkFn f (go x)
      e -> e
    untanh = \case
      Fn Tanh x -> let y = untanh x in Mul [Fn Sinh y, Pow (Fn Cosh y) (Num (-1))]
      Fn f x -> Fn f (untanh x)
      Add xs -> Add (map untanh xs)
      Mul xs -> Mul (map untanh xs)
      Pow b p -> Pow (untanh b) (untanh p)
      e -> e

-- | 정규형 합을 한 분수로 통분하고, 분자에 피타고라스 항등식을 쓴 뒤 공통 인수를 약분한다.
-- 전개가 너무 커지면 'Nothing'.
together :: Expr -> Maybe Expr
together e = do
  let ts = addTerms e
      dens = [Map.fromListWith (+) [(b, k) | Pow b (Num r) <- mulFactors t, isInt r, r < 0, let k = negate (numerator r)] | t <- ts]
      common = Map.unionsWith max dens
      -- 항에는 이미 b^{−own}이 있으므로 b^{common}을 곱하면 b^{common − own}이 된다.
      lift t = mkMul (t : [mkPow b (Num (fromInteger k)) | (b, k) <- Map.toList common])
  numer <- expandSum (map lift ts)
  numer' <- pythagorean numer
  let (g, rest) = commonFactor numer'
  pure (mkMul ([g, rest] <> [mkPow b (Num (fromInteger (negate k))) | (b, k) <- Map.toList common]))

-- | @cosh^n x@(n ≥ 2)를 @(1 + sinh² x)^{n/2}·cosh^{n mod 2} x@로, 또는 @sinh^n@을
-- @(cosh² − 1)^{n/2}·sinh^{n mod 2}@로 바꿔 전개한 것 중 가장 작은 꼴.
pythagorean :: Expr -> Maybe Expr
pythagorean e = Just (minBySize (e : catMaybes [via Cosh Sinh 1, via Sinh Cosh (-1)]))
  where
    via from to sign = expandSum [subTerm from to sign t | t <- addTerms e]
    subTerm from to sign t = mkMul (map (subFactor from to sign) (mulFactors t))
    subFactor from to sign = \case
      Pow (Fn f x) (Num r)
        | f == from,
          isInt r,
          let n = numerator r,
          n >= 2,
          n <= 8 ->
            mkMul
              [ mkPow (Fn from x) (Num (fromInteger (n `mod` 2))),
                Pow (Add [Num sign, Pow (Fn to x) (Num 2)]) (Num (fromInteger (n `div` 2)))
              ]
      x -> x

-- | 합의 모든 항에 공통인 단항 인수(숫자 지수의 밑만)와, 그것으로 나눈 합.
commonFactor :: Expr -> (Expr, Expr)
commonFactor e = case addTerms e of
  [_] -> (Num 1, e)
  ts ->
    let powers t = Map.fromListWith (+) [baseExpNum f | f <- mulFactors t, not (isNum f)]
        ms = map powers ts
        g = foldr1 (Map.intersectionWith min) ms
        g' = Map.filter (> 0) g
        factor = mkMul [mkPow b (Num r) | (b, r) <- Map.toList g']
        divide t = mkMul (t : [mkPow b (Num (negate r)) | (b, r) <- Map.toList g'])
     in if Map.null g' then (Num 1, e) else (factor, mkAdd (map divide ts))
  where
    baseExpNum f = case baseExp f of
      (b, Num r) | not (isConstE b) -> (b, r)
      _ -> (f, 1)
    isConstE = \case Const E -> True; _ -> False

-- | 정규형 식들의 합을 단항식의 합으로 전개한다. 항이 너무 많아지면 'Nothing'.
expandSum :: [Expr] -> Maybe Expr
expandSum xs = mkAdd . concat <$> traverse expandTerm xs

expandTerm :: Expr -> Maybe [Expr]
expandTerm = \case
  Add ts -> concat <$> traverse expandTerm ts
  Mul fs -> foldr step (Just [Num 1]) fs
  p@(Pow b (Num r))
    | Add _ <- b,
      isInt r,
      numerator r >= 2,
      numerator r <= 4 ->
        expandTerm (Mul (replicate (fromInteger (numerator r)) b))
    | otherwise -> Just [p]
  t -> Just [t]
  where
    step f acc = do
      xs <- expandTerm f
      ys <- acc
      let out = [mkMul [x, y] | x <- xs, y <- ys]
      if length out > maxTerms then Nothing else Just out

maxTerms :: Int
maxTerms = 256

-- | 같은 인자의 @sinh^m·cosh^n@(부호가 반대)을 @tanh@로 접는다.
refold :: Expr -> Expr
refold = \case
  Add xs -> mkAdd (map refold xs)
  Mul xs -> foldTanh (map refold xs)
  Pow b p -> mkPow (refold b) (refold p)
  Fn f x -> mkFn f (refold x)
  e -> e
  where
    foldTanh fs =
      let pw f = case f of
            Pow (Fn g x) (Num r) -> Just (g, x, r)
            Fn g x -> Just (g, x, 1)
            _ -> Nothing
          sinhs = Map.fromListWith (+) [(x, r) | Just (Sinh, x, r) <- map pw fs]
          coshs = Map.fromListWith (+) [(x, r) | Just (Cosh, x, r) <- map pw fs]
          pairs = Map.filter (\(m, n) -> m * n < 0) (Map.intersectionWith (,) sinhs coshs)
          moved x = case pw x of
            Just (g, a, _) -> (g == Sinh || g == Cosh) && Map.member a pairs
            Nothing -> False
          kept = filter (not . moved) fs
          new =
            concat
              [ [mkPow (Fn Sinh a) (Num (m - s * k)), mkPow (Fn Cosh a) (Num (n + s * k)), Pow (Fn Tanh a) (Num (s * k))]
              | (a, (m, n)) <- Map.toList pairs,
                let k = min (abs m) (abs n)
                    s = signum m
              ]
       in mkMul (kept <> map tidyPow new)
    tidyPow = \case
      Pow x (Num 1) -> x
      x -> x

-- ---------------------------------------------------------------- 지수 함수

-- | 분모의 합에 @e^{−a}@ 항이 있으면 분자·분모에 @e^{a}@를 곱한다
-- (@ε e^{−βε}/(1 + e^{−βε}) → ε/(e^{βε} + 1)@).
posExp :: Expr -> Expr
posExp = \case
  Add xs -> mkAdd (map posExp xs)
  Mul xs -> mkMul (concatMap (flip1 . posExp) xs)
  Pow b p -> flipPow (posExp b) (posExp p)
  Fn f x -> mkFn f (posExp x)
  e -> e
  where
    flip1 = \case
      Pow (Add ts) (Num n) | n < 0, Just a <- negExpArg ts -> lifted ts n a
      x -> [x]
    flipPow b p = case (b, p) of
      (Add ts, Num n) | n < 0, Just a <- negExpArg ts -> mkMul (lifted ts n a)
      _ -> mkPow b p
    lifted ts n a =
      [ mkPow (mkAdd [mkMul [t, Fn Exp a] | t <- ts]) (Num n),
        mkFn Exp (mkMul [a, Num (negate n)])
      ]
    negExpArg ts = case [negateE x | t <- ts, Fn Exp x <- mulFactors t, isNegative x] of
      a : _ -> Just a
      [] -> Nothing

-- | 합 안의 @c·e^{a}·R ± c·e^{−a}·R@를 @2c·cosh(a)·R@ 또는 @2c·sinh(a)·R@로.
expToHyper :: Expr -> Expr
expToHyper = \case
  Add xs -> pairUp (addTerms (mkAdd (map expToHyper xs)))
  Mul xs -> mkMul (map expToHyper xs)
  Pow b p -> mkPow (expToHyper b) (expToHyper p)
  Fn f x -> mkFn f (expToHyper x)
  e -> e
  where
    -- 항을 (지수 인자, 나머지, 계수)로.
    split t =
      let (rest, c) = splitCoef t
          fs = mulFactors rest
       in case [x | Fn Exp x <- fs] of
            [x] -> Just (x, mkMul [f | f <- fs, not (isExp f)], c)
            _ -> Nothing
    isExp = \case Fn Exp _ -> True; _ -> False
    pairUp ts = mkAdd (go ts)
    go [] = []
    go (t : rest) = case split t of
      Just (a, r, c)
        | (before, m : after) <- break (matches a r c) rest,
          Just (_, _, c') <- split m ->
            let a' = if isNegative a then negateE a else a
                hyp
                  | c' == c = Fn Cosh a'
                  | isNegative a = mkMul [Num (-1), Fn Sinh a']
                  | otherwise = Fn Sinh a'
             in mkMul [Num (2 * c), hyp, r] : go (before <> after)
      _ -> t : go rest
    matches a r c t = case split t of
      Just (a', r', c') -> a' == negateE a && r' == r && (c' == c || c' == negate c)
      Nothing -> False

-- ---------------------------------------------------------------- 로그

-- | 합 안의 유리수 계수 로그들을 하나로 묶는다(@log a + 2 log b → log(a b²)@).
logCombine :: Expr -> Expr
logCombine = \case
  Add xs ->
    let ts = addTerms (mkAdd (map logCombine xs))
        one t = case splitCoef t of
          (Fn Log y, c) -> Left (y, c)
          _ -> Right t
        parts = map one ts
        logs = lefts parts
        -- 계수가 모두 음수면 부호를 밖으로 뺀다(−log a − log b → −log(a b)).
        sign = if all ((< 0) . snd) logs then -1 else 1
        combined = mkMul [Num sign, mkFn Log (mkMul [mkPow y (Num (sign * c)) | (y, c) <- logs])]
     in if length logs < 2
          then mkAdd ts
          else mkAdd (combined : rights parts)
  Mul xs -> mkMul (map logCombine xs)
  Pow b p -> mkPow (logCombine b) (logCombine p)
  Fn f x -> mkFn f (logCombine x)
  e -> e

-- | 로그 안의 곱·거듭제곱을 푼다(@log(a b^c) → log a + c log b@). 음수 숫자 인수는 두고 둔다.
expandLog :: Expr -> Expr
expandLog = \case
  Fn Log x -> case canon (expandLog x) of
    Mul fs | all positiveFactor fs -> mkAdd [expandLog (mkFn Log f) | f <- fs]
    Pow b p -> mkMul [p, expandLog (mkFn Log b)]
    y -> mkFn Log y
  Add xs -> mkAdd (map expandLog xs)
  Mul xs -> mkMul (map expandLog xs)
  Pow b p -> mkPow (expandLog b) (expandLog p)
  Fn f x -> mkFn f (expandLog x)
  e -> e
  where
    positiveFactor = \case
      Num r -> r > 0
      _ -> True

-- ---------------------------------------------------------------- 도움 함수

-- | 기호를 식으로 바꾼다.
subst :: Text -> Expr -> Expr -> Expr
subst v by = \case
  Sym s | s == v -> by
  Add xs -> Add (map (subst v by) xs)
  Mul xs -> Mul (map (subst v by) xs)
  Pow b p -> Pow (subst v by b) (subst v by p)
  Fn f x -> Fn f (subst v by x)
  e -> e

-- | 노드 수.
size :: Expr -> Int
size = \case
  Add xs -> 1 + sum (map size xs)
  Mul xs -> 1 + sum (map size xs)
  Pow b p -> 1 + size b + size p
  Fn _ x -> 1 + size x
  _ -> 1

minBySize :: [Expr] -> Expr
minBySize = foldr1 (\a b -> if size a <= size b then a else b)

addTerms :: Expr -> [Expr]
addTerms = \case
  Add ts -> ts
  t -> [t]

mulFactors :: Expr -> [Expr]
mulFactors = \case
  Mul fs -> fs
  f -> [f]

collect :: ([Expr] -> Expr) -> Expr -> [Expr] -> Expr
collect node unit = \case
  [] -> unit
  [x] -> x
  xs -> node xs

isInt :: Rational -> Bool
isInt r = denominator r == 1

isNum :: Expr -> Bool
isNum = \case
  Num _ -> True
  _ -> False
