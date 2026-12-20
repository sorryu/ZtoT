{-# OPTIONS_GHC -Wno-orphans #-}

-- | 식 트리 JSON 변환. schema/expr.schema.json의 제약(필드 목록, 문자열 형식,
-- 인자 개수, 기약분수)을 읽을 때 모두 검사해, 스키마 밖의 입력은 거부한다.
module Json () where

import Control.Monad (forM_, unless, when)
import Data.Aeson
import Data.Aeson.Key qualified as Key
import Data.Aeson.KeyMap qualified as KeyMap
import Data.Aeson.Types (Parser)
import Data.Char (isAsciiLower, isAsciiUpper, isDigit)
import Data.Maybe (fromMaybe)
import Data.Ratio (denominator, numerator, (%))
import Data.Text (Text)
import Data.Text qualified as T
import Expr

instance ToJSON Expr where
  toJSON = \case
    Num r ->
      object ["op" .= str "num", "p" .= showT (numerator r), "q" .= showT (denominator r)]
    Flt v d -> object (["op" .= str "float", "v" .= v] <> maybe [] (\n -> ["dps" .= n]) d)
    Const c -> object ["op" .= str "const", "name" .= constName c]
    Sym s -> object ["op" .= str "sym", "name" .= s]
    Add xs -> node "add" xs
    Mul xs -> node "mul" xs
    Pow b e -> node "pow" [b, e]
    Fn f x -> node (fnName f) [x]
    where
      node :: Text -> [Expr] -> Value
      node op xs = object ["op" .= op, "args" .= xs]
      showT = T.pack . show :: Integer -> Text

instance FromJSON Expr where
  parseJSON = withObject "expr" $ \o -> do
    op <- o .: "op"
    case op of
      "num" -> do
        onlyKeys o ["op", "p", "q"]
        p <- o .: "p" >>= integerText "p"
        q <- o .: "q" >>= integerText "q"
        when (q <= 0) $ fail "num: q는 양의 정수여야 합니다"
        let r = p % q
        when (numerator r /= p) $ fail "num: p/q가 기약분수가 아닙니다"
        pure (Num r)
      "float" -> do
        onlyKeys o ["op", "v", "dps"]
        v <- o .: "v"
        unless (isDecimal v) $ fail ("float: 10진 수가 아닙니다: " <> T.unpack v)
        d <- o .:? "dps"
        forM_ d $ \n -> when (n < 1) $ fail "float: dps는 1 이상이어야 합니다"
        pure (Flt v d)
      "const" -> do
        onlyKeys o ["op", "name"]
        name <- o .: "name"
        maybe (fail ("const: 알 수 없는 상수: " <> T.unpack name)) (pure . Const) (constFromName name)
      "sym" -> do
        onlyKeys o ["op", "name"]
        name <- o .: "name"
        unless (isSymName name) $ fail ("sym: 쓸 수 없는 이름: " <> T.unpack name)
        pure (Sym name)
      "add" -> Add <$> argsAtLeast o 2
      "mul" -> Mul <$> argsAtLeast o 2
      "pow" ->
        argsExactly o 2 >>= \case
          [b, e] -> pure (Pow b e)
          _ -> fail "pow: 인자는 2개여야 합니다"
      _
        | Just f <- fnFromName op ->
            argsExactly o 1 >>= \case
              [x] -> pure (Fn f x)
              _ -> fail (T.unpack op <> ": 인자는 1개여야 합니다")
      _ -> fail ("알 수 없는 op: " <> T.unpack op)

str :: Text -> Text
str = id

-- | 허용된 필드 외의 필드가 있으면 실패(스키마의 additionalProperties: false).
onlyKeys :: Object -> [Text] -> Parser ()
onlyKeys o allowed =
  case filter (`notElem` allowed) (map Key.toText (KeyMap.keys o)) of
    [] -> pure ()
    extra -> fail ("허용되지 않은 필드: " <> T.unpack (T.intercalate ", " extra))

args :: Object -> Parser [Expr]
args o = do
  onlyKeys o ["op", "args"]
  o .: "args"

argsAtLeast :: Object -> Int -> Parser [Expr]
argsAtLeast o n = do
  xs <- args o
  when (length xs < n) $ fail ("args는 " <> show n <> "개 이상이어야 합니다")
  pure xs

argsExactly :: Object -> Int -> Parser [Expr]
argsExactly o n = do
  xs <- args o
  when (length xs /= n) $ fail ("args는 " <> show n <> "개여야 합니다")
  pure xs

-- | 문자열 정수 @^-?(0|[1-9][0-9]*)$@.
integerText :: String -> Text -> Parser Integer
integerText field t =
  let (sign, digits) = maybe (1, t) (-1,) (T.stripPrefix "-" t)
   in if isNatural digits
        then pure (sign * read (T.unpack digits))
        else fail (field <> ": 정수 문자열이 아닙니다: " <> T.unpack t)
  where
    isNatural d = d == "0" || (not (T.null d) && T.head d /= '0' && T.all isDigit d)

-- | 10진 수 @^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$@.
isDecimal :: Text -> Bool
isDecimal t0 = not (T.null intPart) && fracOk && expOk
  where
    t1 = fromMaybe t0 (T.stripPrefix "-" t0)
    (intPart, r1) = T.span isDigit t1
    (fracOk, r2) = case T.stripPrefix "." r1 of
      Just r -> let (d, r') = T.span isDigit r in (not (T.null d), r')
      Nothing -> (True, r1)
    expOk = case T.uncons r2 of
      Nothing -> True
      Just (c, r)
        | c == 'e' || c == 'E' ->
            let r' = case T.uncons r of
                  Just (s, rest) | s == '+' || s == '-' -> rest
                  _ -> r
             in not (T.null r') && T.all isDigit r'
      _ -> False

-- | 기호 이름 @^[A-Za-z][A-Za-z0-9_]{0,31}$@.
isSymName :: Text -> Bool
isSymName t = case T.uncons t of
  Just (c, rest) ->
    isAsciiLetter c && T.length rest <= 31 && T.all (\x -> isAsciiLetter x || isDigit x || x == '_') rest
  Nothing -> False
  where
    isAsciiLetter x = isAsciiUpper x || isAsciiLower x
