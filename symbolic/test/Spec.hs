{-# OPTIONS_GHC -Wno-orphans #-}

module Main (main) where

import Data.Aeson (decode, eitherDecode, encode, object, withObject, (.:), (.=))
import Data.Aeson.Types (Parser, parseMaybe)
import Data.ByteString qualified as BS
import Data.ByteString.Builder qualified as B
import Data.ByteString.Lazy qualified as BL
import Data.ByteString.Lazy.Char8 qualified as BLC
import Data.Either (isLeft)
import Data.IORef
import Data.Ratio ((%))
import Data.Text qualified as T
import DiffSpec qualified
import Expr
import Json ()
import Network.HTTP.Types
import Network.Wai
import Network.Wai.Internal (ResponseReceived (..))
import Server (app, maxBodyBytes, parseAddr)
import SimplifySpec qualified
import Test.Hspec
import Test.QuickCheck hiding (Fn)

main :: IO ()
main = hspec $ do
  DiffSpec.spec
  SimplifySpec.spec

  describe "식 트리 JSON" $ do
    it "임의 식이 인코딩 → 디코딩 후 같다" $
      property $
        \(e :: Expr) -> decode (encode e) === Just e

    it "Python to_tree 꼴의 예(이준위계 ln Z)를 읽는다" $ do
      let src =
            "{\"op\":\"log\",\"args\":[{\"op\":\"add\",\"args\":[{\"op\":\"num\",\"p\":\"1\",\"q\":\"1\"},\
            \{\"op\":\"exp\",\"args\":[{\"op\":\"mul\",\"args\":[{\"op\":\"num\",\"p\":\"-1\",\"q\":\"1\"},\
            \{\"op\":\"sym\",\"name\":\"beta\"},{\"op\":\"sym\",\"name\":\"epsilon\"}]}]}]}]}"
      decode src
        `shouldBe` Just
          (Fn Log (Add [Num 1, Fn Exp (Mul [Num (-1), Sym "beta", Sym "epsilon"])]))

    it "float는 문자열과 dps를 그대로 돌려준다" $ do
      let src = "{\"dps\":15,\"op\":\"float\",\"v\":\"6.022e23\"}"
      fmap encode (decode src :: Maybe Expr) `shouldBe` Just src

    mapM_
      rejects
      [ ("모르는 op", "{\"op\":\"sum\",\"args\":[]}"),
        ("허용되지 않은 필드", "{\"op\":\"sym\",\"name\":\"x\",\"extra\":1}"),
        ("기약분수가 아님", "{\"op\":\"num\",\"p\":\"2\",\"q\":\"4\"}"),
        ("분모 0", "{\"op\":\"num\",\"p\":\"1\",\"q\":\"0\"}"),
        ("분모 음수", "{\"op\":\"num\",\"p\":\"1\",\"q\":\"-2\"}"),
        ("앞자리 0", "{\"op\":\"num\",\"p\":\"01\",\"q\":\"1\"}"),
        ("float 형식", "{\"op\":\"float\",\"v\":\"1e+-3\"}"),
        ("float 소수점 뒤 빈칸", "{\"op\":\"float\",\"v\":\"1.\"}"),
        ("dps 0", "{\"op\":\"float\",\"v\":\"1.5\",\"dps\":0}"),
        ("기호 이름", "{\"op\":\"sym\",\"name\":\"1x\"}"),
        ("기호 이름 33자", "{\"op\":\"sym\",\"name\":\"a" <> BLC.replicate 32 'b' <> "\"}"),
        ("상수 이름", "{\"op\":\"const\",\"name\":\"tau\"}"),
        ("add 인자 1개", "{\"op\":\"add\",\"args\":[{\"op\":\"sym\",\"name\":\"x\"}]}"),
        ("pow 인자 3개", "{\"op\":\"pow\",\"args\":[" <> x <> "," <> x <> "," <> x <> "]}"),
        ("exp 인자 2개", "{\"op\":\"exp\",\"args\":[" <> x <> "," <> x <> "]}")
      ]

  describe "parseAddr" $ do
    it "host:port를 나눈다" $ parseAddr "127.0.0.1:8002" `shouldBe` Just ("127.0.0.1", 8002)
    it "IPv6는 마지막 콜론에서 나눈다" $ parseAddr "::1:8002" `shouldBe` Just ("::1", 8002)
    it "포트가 없거나 범위 밖이면 거부" $ do
      parseAddr "127.0.0.1" `shouldBe` Nothing
      parseAddr "127.0.0.1:0" `shouldBe` Nothing
      parseAddr "127.0.0.1:70000" `shouldBe` Nothing

  describe "HTTP" $ do
    it "GET /internal/health" $ do
      (st, body) <- call methodGet ["internal", "health"] ""
      st `shouldBe` 200
      decode body `shouldBe` Just (object ["status" .= ("ok" :: T.Text)])

    it "POST /internal/v1/echo는 받은 식을 돌려준다" $ do
      let e = Pow (Add [Sym "beta", Num (3 % 2)]) (Fn Cosh (Const Pi))
      (st, body) <- call methodPost ["internal", "v1", "echo"] (encode e)
      st `shouldBe` 200
      decode body `shouldBe` Just e

    it "스키마 밖의 식은 400 invalid-expr" $ do
      (st, body) <- call methodPost ["internal", "v1", "echo"] "{\"op\":\"sum\"}"
      st `shouldBe` 400
      errorCode body `shouldBe` Just "invalid-expr"

    it "본문이 상한을 넘으면 413" $ do
      (st, _) <- call methodPost ["internal", "v1", "echo"] (BLC.replicate (fromIntegral maxBodyBytes + 1) ' ')
      st `shouldBe` 413

    it "POST /internal/v1/derive는 F·U·S·Cv 식 트리를 돌려준다" $ do
      let lnZ = Fn Log (Add [Num 1, Fn Exp (Mul [Num (-1), Sym "beta", Sym "epsilon"])])
      (st, body) <- call methodPost ["internal", "v1", "derive"] (encode (object ["ln_z" .= lnZ]))
      st `shouldBe` 200
      let keys = parseMaybe (withObject "derived" $ \o -> mapM (\k -> o .: k :: Parser Expr) ["f", "u", "s", "cv"]) =<< decode body
      fmap length keys `shouldBe` Just 4

    it "derive: 표시용 식 트리(display)와 LaTeX(display_latex), T면 β = 1/T" $ do
      let lnZ = Fn Log (Add [Num 1, Fn Exp (Mul [Num (-1), Sym "beta", Sym "epsilon"])])
          req temp = encode (object ["ln_z" .= lnZ, "temperature_variable" .= (temp :: T.Text)])
          field k = parseMaybe (withObject "derived" $ \o -> o .: k >>= withObject "four" (.: "u"))
      (st, body) <- call methodPost ["internal", "v1", "derive"] (req "beta")
      st `shouldBe` 200
      (field "display" =<< decode body :: Maybe Expr) `shouldSatisfy` (/= Nothing)
      (field "display_latex" =<< decode body :: Maybe T.Text)
        `shouldBe` Just "\\frac{\\epsilon}{e^{\\beta \\epsilon} + 1}"
      (_, bodyT) <- call methodPost ["internal", "v1", "derive"] (req "T")
      (field "display_latex" =<< decode bodyT :: Maybe T.Text)
        `shouldBe` Just "\\frac{\\epsilon}{e^{\\frac{\\epsilon}{T}} + 1}"

    it "derive: temperature_variable이 beta·T가 아니면 400" $ do
      (st, _) <- call methodPost ["internal", "v1", "derive"] (encode (object ["ln_z" .= x', "temperature_variable" .= ("t" :: T.Text)]))
      st `shouldBe` 400

    it "derive: ln_z가 없거나 다른 필드가 있으면 400" $ do
      (st1, _) <- call methodPost ["internal", "v1", "derive"] (encode (object ["x" .= x']))
      st1 `shouldBe` 400
      (st2, _) <- call methodPost ["internal", "v1", "derive"] (encode (object ["ln_z" .= x', "t" .= x']))
      st2 `shouldBe` 400

    it "derive: 온도에 의존하는 트라이감마는 422 unsupported-derivation" $ do
      let lnZ = Fn Trigamma (Sym "beta")
      (st, body) <- call methodPost ["internal", "v1", "derive"] (encode (object ["ln_z" .= lnZ]))
      st `shouldBe` 422
      errorCode body `shouldBe` Just "unsupported-derivation"

    it "conjugates: P를 유도하고 압력이 부피에 무관하면 G와 H만 반환한다" $ do
      let v = Sym "V"
          lnZ = Mul [Sym "beta", v]
          req = encode (object ["ln_z" .= lnZ, "signs" .= object ["V" .= (1 :: Int)], "volume" .= ("V" :: T.Text)])
      (st, body) <- call methodPost ["internal", "v1", "conjugates"] req
      st `shouldBe` 200
      let fields = withObject "response" $ \o -> do
            p <- o .: "conjugates" >>= withObject "conjugates" (.: "V") >>= withObject "V" (.: "expr")
            ks <- o .: "derived" >>= withObject "derived" (pure . length)
            pure (p :: Expr, ks)
      (decode body >>= parseMaybe fields) `shouldBe` Just (Num 1, 2)

    it "메서드가 다르면 405, 없는 경로는 404" $ do
      (st1, _) <- call methodGet ["internal", "v1", "echo"] ""
      st1 `shouldBe` 405
      (st2, _) <- call methodGet ["nope"] ""
      st2 `shouldBe` 404
  where
    x' = Sym "x"
    x = "{\"op\":\"sym\",\"name\":\"x\"}"
    rejects (name, src) =
      it ("거부: " <> name) $ (eitherDecode src :: Either String Expr) `shouldSatisfy` isLeft

-- | 앱을 직접 호출해 상태 코드와 본문을 얻는다.
call :: Method -> [T.Text] -> BL.ByteString -> IO (Int, BL.ByteString)
call method path body = do
  chunks <- newIORef (BL.toChunks body)
  let next = atomicModifyIORef' chunks $ \case
        [] -> ([], BS.empty)
        c : cs -> (cs, c)
      req = setRequestBodyChunks next defaultRequest {requestMethod = method, pathInfo = path}
  out <- newIORef Nothing
  _ <- app req $ \res -> do
    let (st, _, withBody) = responseToStream res
    acc <- newIORef mempty
    withBody $ \stream -> stream (\b -> modifyIORef' acc (<> b)) (pure ())
    b <- readIORef acc
    writeIORef out (Just (statusCode st, B.toLazyByteString b))
    pure ResponseReceived
  maybe (fail "응답 없음") pure =<< readIORef out

errorCode :: BL.ByteString -> Maybe T.Text
errorCode body = decode body >>= parseMaybe (withObject "body" $ \o -> o .: "error" >>= (.: "code"))

instance Arbitrary Expr where
  arbitrary = sized go
    where
      go 0 = leaf
      go n =
        frequency
          [ (3, leaf),
            (2, Add <$> listOf2 (go (n `div` 3))),
            (2, Mul <$> listOf2 (go (n `div` 3))),
            (1, Pow <$> go (n `div` 2) <*> go (n `div` 2)),
            (2, Fn <$> arbitraryBoundedEnum <*> go (n - 1))
          ]
      listOf2 g = (\a b cs -> a : b : cs) <$> g <*> g <*> resize 2 (listOf g)
      leaf =
        oneof
          [ Num <$> ((%) <$> arbitrary <*> (getPositive <$> arbitrary)),
            Flt <$> floatText <*> oneof [pure Nothing, Just . getPositive <$> arbitrary],
            Const <$> arbitraryBoundedEnum,
            Sym <$> elements ["beta", "epsilon", "N", "omega_0", "E_1", "hbar"]
          ]
      floatText = do
        m <- arbitrary :: Gen Integer
        f <- getNonNegative <$> (arbitrary :: Gen (NonNegative Int))
        ex <- oneof [pure "", ("e" <>) . show <$> (arbitrary :: Gen Int)]
        pure (T.pack (show m <> "." <> show f <> ex))
