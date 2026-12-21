-- | 내부 REST 엔드포인트. 오류 본문은 compute와 같은 꼴 @{"error": {"code", "message"}}@.
module Server
  ( app,
    parseAddr,
    maxBodyBytes,
  )
where

import Conjugates (deriveConjugates)
import Control.Monad (unless)
import Data.Aeson
import Data.Aeson.Key qualified as Key
import Data.Aeson.KeyMap qualified as KeyMap
import Data.Aeson.Types (Parser, parseEither)
import Data.ByteString qualified as BS
import Data.Map.Strict (Map)
import Data.Map.Strict qualified as Map
import Data.Text (Text)
import Data.Text qualified as T
import Diff (Derived (..), DiffError (..), deriveThermo)
import Display (Shown (..), best, displayForms, render)
import Expr (Expr)
import Json ()
import Network.HTTP.Types
import Network.Wai
import Text.Read (readMaybe)

-- | 요청 본문 상한(바이트). compute가 식을 500자·노드 200개로 제한하므로 충분히 크다.
maxBodyBytes :: Int
maxBodyBytes = 1024 * 1024

app :: Application
app req respond = case (requestMethod req, pathInfo req) of
  (m, ["internal", "health"])
    | m == methodGet -> respond (json status200 (object ["status" .= ("ok" :: Text)]))
    | otherwise -> respond notAllowed
  (m, ["internal", "v1", "echo"])
    | m == methodPost -> withBody parseJSON req respond (respond . json status200 . toJSON @Expr)
    | otherwise -> respond notAllowed
  (m, ["internal", "v1", "derive"])
    | m == methodPost -> withBody deriveRequest req respond $ \(lnZ, temp) ->
        respond $ case deriveThermo lnZ of
          Left (Unsupported msg) -> apiError status422 "unsupported-derivation" msg
          Right d ->
            let shown = displayForms lnZ (dU d) (dCv d)
                four g = object ["f" .= g (sF shown), "u" .= g (sU shown), "s" .= g (sS shown), "cv" .= g (sCv shown)]
             in json status200 $
                  object
                    [ "f" .= dF d,
                      "u" .= dU d,
                      "s" .= dS d,
                      "cv" .= dCv d,
                      "display" .= four toJSON,
                      "display_latex" .= four (toJSON . render temp)
                    ]
    | otherwise -> respond notAllowed
  (m, ["internal", "v1", "conjugates"])
    | m == methodPost -> withBody conjugatesRequest req respond $ \(lnZ, temp, signs, volume) ->
        respond $ case deriveConjugates lnZ signs volume of
          Left (Unsupported msg) -> apiError status422 "unsupported-derivation" msg
          Right (quantities, derived) ->
            let shown e = object ["expr" .= e, "latex" .= render temp (best e)]
             in json status200 (object ["conjugates" .= fmap shown quantities, "derived" .= fmap shown derived])
    | otherwise -> respond notAllowed
  _ -> respond (apiError status404 "not-found" "없는 경로입니다.")

-- | @{"ln_z": <식 트리>, "temperature_variable": "beta" | "T"}@(온도 변수는 선택, 기본 @beta@).
-- 다른 필드는 받지 않는다.
deriveRequest :: Value -> Parser (Expr, Text)
deriveRequest = withObject "derive request" $ \o -> do
  checkKeys o ["ln_z", "temperature_variable"]
  readExpression o

conjugatesRequest :: Value -> Parser (Expr, Text, Map Text Integer, Maybe Text)
conjugatesRequest = withObject "conjugates request" $ \o -> do
  checkKeys o ["ln_z", "temperature_variable", "signs", "volume"]
  (lnZ, temp) <- readExpression o
  signs <- o .: "signs"
  volume <- o .:? "volume"
  unless (all (`elem` [-1, 1]) signs) $ fail "공액량의 부호는 -1 또는 1입니다."
  unless (all (\v -> Map.lookup v signs == Just 1) volume) $ fail "부피의 미분 부호는 1입니다."
  pure (lnZ, temp, signs, volume)

checkKeys :: Object -> [Text] -> Parser ()
checkKeys o allowed =
  case filter (`notElem` allowed) (map Key.toText (KeyMap.keys o)) of
    [] -> pure ()
    extra -> fail ("허용되지 않은 필드: " <> T.unpack (T.intercalate ", " extra))

readExpression :: Object -> Parser (Expr, Text)
readExpression o = do
  temp <- o .:? "temperature_variable" .!= "beta"
  unless (temp `elem` ["beta", "T"]) $ fail "temperature_variable은 beta 또는 T입니다."
  lnZ <- o .: "ln_z"
  pure (lnZ, temp)

-- | 본문을 읽어 넘긴다. 너무 크면 413, 식 트리가 올바르지 않으면 400.
withBody ::
  (Value -> Parser a) ->
  Request ->
  (Response -> IO ResponseReceived) ->
  (a -> IO ResponseReceived) ->
  IO ResponseReceived
withBody p req respond k = do
  body <- readBody req
  case body of
    Nothing -> respond (apiError status413 "too-large" "요청 본문이 너무 큽니다.")
    Just b -> case eitherDecodeStrict' b >>= parseEither p of
      Left err -> respond (apiError status400 "invalid-expr" ("식 트리가 올바르지 않습니다: " <> T.pack err))
      Right x -> k x

-- | 상한을 넘으면 'Nothing'.
readBody :: Request -> IO (Maybe BS.ByteString)
readBody req = go 0 []
  where
    go n acc = do
      chunk <- getRequestBodyChunk req
      if BS.null chunk
        then pure (Just (BS.concat (reverse acc)))
        else
          let n' = n + BS.length chunk
           in if n' > maxBodyBytes then pure Nothing else go n' (chunk : acc)

json :: Status -> Value -> Response
json st v = responseLBS st [(hContentType, "application/json")] (encode v)

apiError :: Status -> Text -> Text -> Response
apiError st code msg = json st (object ["error" .= object ["code" .= code, "message" .= msg]])

notAllowed :: Response
notAllowed = apiError status405 "method-not-allowed" "허용되지 않은 메서드입니다."

-- | @host:port@ 꼴의 주소를 나눈다. 포트는 1~65535.
parseAddr :: String -> Maybe (String, Int)
parseAddr s = case break (== ':') (reverse s) of
  (rp, ':' : rh) | not (null rh) -> do
    port <- readMaybe (reverse rp)
    if port >= 1 && port <= 65535 then Just (reverse rh, port) else Nothing
  _ -> Nothing
