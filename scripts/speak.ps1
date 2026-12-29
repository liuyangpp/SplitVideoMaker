$ErrorActionPreference='Stop'
$voice=New-Object -ComObject SAPI.SpVoice
$cn=$voice.GetVoices('Language=804')
if (!$cn.Count){throw 'Chinese voice missing'}
$voice.Voice=$cn.Item(0)
foreach($line in (Get-Content -LiteralPath 'speech.json' -Encoding UTF8 -Raw | ConvertFrom-Json)){
 $stream=New-Object -ComObject SAPI.SpFileStream
 $stream.Open((Join-Path $PWD ('voice-'+[int]$line.start+'.wav')),3,$false)
 try{
  $voice.AudioOutputStream=$stream
  $voice.Rate=[int]$line.rate
  $null=$voice.Speak([string]$line.text,16)
 }finally{$stream.Close()}
}
