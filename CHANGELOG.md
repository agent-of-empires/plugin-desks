# Changelog

## [0.32.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.31.0...v0.32.0) (2027-01-02)


### Features

* **desk:** open a card's session and its panes in split view ([#344](https://github.com/agent-of-empires/plugin-desks/issues/344)) ([2ee933f](https://github.com/agent-of-empires/plugin-desks/commit/2ee933fc358cd9a2fbc542284d72ea59569c6f00))
* **desk:** show the active card's session panes in its context area ([#346](https://github.com/agent-of-empires/plugin-desks/issues/346)) ([b32b329](https://github.com/agent-of-empires/plugin-desks/commit/b32b329656c101f312c4ef8e2d921b834b5f5022))


### Bug Fixes

* **desk:** don't interrupt the orchestrator for other people's PRs ([#360](https://github.com/agent-of-empires/plugin-desks/issues/360)) ([240355e](https://github.com/agent-of-empires/plugin-desks/commit/240355e28414efd57f3509a2a7871fd27835dbfa))
* **desk:** keep a session's result and its end until they are read ([#359](https://github.com/agent-of-empires/plugin-desks/issues/359)) ([5726f9f](https://github.com/agent-of-empires/plugin-desks/commit/5726f9f71225839e76a56cdf650e7a739ba19922))
* **desk:** start sessions without aoe's view flags ([#358](https://github.com/agent-of-empires/plugin-desks/issues/358)) ([79cbc4b](https://github.com/agent-of-empires/plugin-desks/commit/79cbc4be4fc9a4e0d644fc88aa1a0e942db8a22e))
* **look:** scope the loose PRs to the desk's item repositories ([#362](https://github.com/agent-of-empires/plugin-desks/issues/362)) ([903a3fc](https://github.com/agent-of-empires/plugin-desks/commit/903a3fca1d90c547396d41adf862bfc1d2fa021e))
* **page:** let the Done section show the cards the worker omitted ([#342](https://github.com/agent-of-empires/plugin-desks/issues/342)) ([74d9668](https://github.com/agent-of-empires/plugin-desks/commit/74d96688ce0813957dc357ad45c8e8ba9ad970a7))

## [0.31.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.30.0...v0.31.0) (2026-12-30)


### Features

* choose the agent and model where a desk is added ([#337](https://github.com/agent-of-empires/plugin-desks/issues/337)) ([0192afa](https://github.com/agent-of-empires/plugin-desks/commit/0192afa569953f03ee7f9bd6ed0d43957481f3b9))


### Bug Fixes

* **desk:** close the older races while aoe answers ([#338](https://github.com/agent-of-empires/plugin-desks/issues/338)) ([c2e69cb](https://github.com/agent-of-empires/plugin-desks/commit/c2e69cbccb7480f86ec5c210f249d530414b5a0d))
* **desk:** lose no answer and no card on a full disk ([#340](https://github.com/agent-of-empires/plugin-desks/issues/340)) ([ff48feb](https://github.com/agent-of-empires/plugin-desks/commit/ff48feb4262a411d41c15c3704d3e2c1ba1cb9cf))

## [0.30.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.29.0...v0.30.0) (2026-12-30)


### Features

* **desk:** one GitHub reader for all desks ([#322](https://github.com/agent-of-empires/plugin-desks/issues/322)) ([f14dd62](https://github.com/agent-of-empires/plugin-desks/commit/f14dd626d81277881d9f458a811d11ee87f5115d))


### Bug Fixes

* **desk:** keep one store per desk, and only whole pull requests ([#329](https://github.com/agent-of-empires/plugin-desks/issues/329)) ([90e0135](https://github.com/agent-of-empires/plugin-desks/commit/90e0135bb579adee2d00795d42dc8c0251e296c7))
* **desk:** one Desks at a time, and no empty desk for an unread file ([#333](https://github.com/agent-of-empires/plugin-desks/issues/333)) ([a7ffbb0](https://github.com/agent-of-empires/plugin-desks/commit/a7ffbb0565abb647ea5ccbf7a44648b5b3f1cb83))
* **desk:** start no orchestrator while aoe lists none of the sessions ([#334](https://github.com/agent-of-empires/plugin-desks/issues/334)) ([867515f](https://github.com/agent-of-empires/plugin-desks/commit/867515ff0909b214b791f460226e231e2083187f))
* keep the tests away from the installed aoe ([#331](https://github.com/agent-of-empires/plugin-desks/issues/331)) ([b9bb9e0](https://github.com/agent-of-empires/plugin-desks/commit/b9bb9e0948e2891da315a5317837d7f9347e214e))
* read a relative DESK_DATA_DIR from the home folder in both views ([#326](https://github.com/agent-of-empires/plugin-desks/issues/326)) ([d7404ac](https://github.com/agent-of-empires/plugin-desks/commit/d7404ac66dd28068597e15a4139038175a9a7f43)), refs [#321](https://github.com/agent-of-empires/plugin-desks/issues/321)
* use the folder aoe started the worker from ([#332](https://github.com/agent-of-empires/plugin-desks/issues/332)) ([fb1df0c](https://github.com/agent-of-empires/plugin-desks/commit/fb1df0c9c0ea9b969f14eb8ce7395388e716642b))

## [0.29.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.28.0...v0.29.0) (2026-12-30)


### Features

* a session's line wakes the orchestrator while it works ([#298](https://github.com/agent-of-empires/plugin-desks/issues/298)) ([da9bd6a](https://github.com/agent-of-empires/plugin-desks/commit/da9bd6a12e1e69d3e93a339afac8f4293e54ab85))
* add optional per-desk working-hours schedule with auto-pause ([#257](https://github.com/agent-of-empires/plugin-desks/issues/257)) ([192b1ba](https://github.com/agent-of-empires/plugin-desks/commit/192b1ba0f663b57c91fc5a6706d8c4feaacbc479))
* **dream:** ask a desk with working hours when its day starts ([#311](https://github.com/agent-of-empires/plugin-desks/issues/311)) ([de85b7d](https://github.com/agent-of-empires/plugin-desks/commit/de85b7d25fa9f0556b9cf55085624efd8196b511))
* **dream:** look at the reviews on your own pull requests too ([#312](https://github.com/agent-of-empires/plugin-desks/issues/312)) ([272a8e6](https://github.com/agent-of-empires/plugin-desks/commit/272a8e6b8fd241eb144147e5cc1b668b5f3e0b15))
* find any card from aoe's search, also by an old answer ([#317](https://github.com/agent-of-empires/plugin-desks/issues/317)) ([f2880b6](https://github.com/agent-of-empires/plugin-desks/commit/f2880b61e9e383f489318a5299d2baafbeec2dad))
* sort the desks by dragging ([#315](https://github.com/agent-of-empires/plugin-desks/issues/315)) ([6ed479c](https://github.com/agent-of-empires/plugin-desks/commit/6ed479cc9d7ef60661e57b2d8f75ef6aab9a7c85))
* **tui:** desk tabs, q quit and ? help ([#296](https://github.com/agent-of-empires/plugin-desks/issues/296)) ([89a01aa](https://github.com/agent-of-empires/plugin-desks/commit/89a01aa65c1960ec2ee334ba3ff7290ffd83b8ee))


### Bug Fixes

* **desk:** keep a session's PLAN or DONE line when a fact follows ([#310](https://github.com/agent-of-empires/plugin-desks/issues/310)) ([384e6bb](https://github.com/agent-of-empires/plugin-desks/commit/384e6bbf1810cabff7cad8b1891dd360a57d4195))
* **desk:** stop assuming Claude in suggested starts and sign-in hint ([#301](https://github.com/agent-of-empires/plugin-desks/issues/301)) ([4678df6](https://github.com/agent-of-empires/plugin-desks/commit/4678df6d65c1ec868f2660e7a03acd8806795d3d))
* **dream:** keep code blocks on list lines, and end a card a Restore took ([#309](https://github.com/agent-of-empires/plugin-desks/issues/309)) ([faab86f](https://github.com/agent-of-empires/plugin-desks/commit/faab86f4a3e5b5571fe17ff2be9e0e7dd1f2efb4)), refs [#308](https://github.com/agent-of-empires/plugin-desks/issues/308)
* **dream:** keep noted reviews to the switch and the GitHub login ([#316](https://github.com/agent-of-empires/plugin-desks/issues/316)) ([6b92109](https://github.com/agent-of-empires/plugin-desks/commit/6b9210922e37488698cc14ee9baec54c369d862f))
* **page:** keep the Ask box's buttons in one row ([#313](https://github.com/agent-of-empires/plugin-desks/issues/313)) ([ed8846b](https://github.com/agent-of-empires/plugin-desks/commit/ed8846ba29e81a65268c229c53b7f8ae85986c27))
* **watch:** keep a comment's path with its text ([#320](https://github.com/agent-of-empires/plugin-desks/issues/320)) ([5cfd208](https://github.com/agent-of-empires/plugin-desks/commit/5cfd2087e00caf028f5394221d8d5e06ecc2ff81))

## [0.28.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.27.0...v0.28.0) (2026-12-30)


### Features

* dream mode suggests one instruction change a night ([#305](https://github.com/agent-of-empires/plugin-desks/issues/305)) ([539eaf6](https://github.com/agent-of-empires/plugin-desks/commit/539eaf666d10a7c6b9c7ecf6a6fd1d476208a5b4))
* send a PR's news straight to the session that owns it ([#283](https://github.com/agent-of-empires/plugin-desks/issues/283)) ([e510c64](https://github.com/agent-of-empires/plugin-desks/commit/e510c6419665a081ebe55bfcd96a9cad187071be))


### Bug Fixes

* **desk:** keep the final drafts path on the card's record ([#303](https://github.com/agent-of-empires/plugin-desks/issues/303)) ([442c7ab](https://github.com/agent-of-empires/plugin-desks/commit/442c7ab5e7ddd8cb57cd0796c28e02e724102b67))

## [0.27.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.26.0...v0.27.0) (2026-12-29)


### Features

* **desks:** tell aoe which sessions the count speaks for ([#294](https://github.com/agent-of-empires/plugin-desks/issues/294)) ([eab4b14](https://github.com/agent-of-empires/plugin-desks/commit/eab4b1479b8edc222506eabcb0370363012d3b38))

## [0.26.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.25.0...v0.26.0) (2026-12-29)


### Features

* **desks:** one status line per item, worked out from what the desk knows ([#285](https://github.com/agent-of-empires/plugin-desks/issues/285)) ([cc5ea9e](https://github.com/agent-of-empires/plugin-desks/commit/cc5ea9eadde27732dcdc8acfc0e658c197a8cc96))
* **page:** a copy button on each text block of a card ([#290](https://github.com/agent-of-empires/plugin-desks/issues/290)) ([282b230](https://github.com/agent-of-empires/plugin-desks/commit/282b230e3a12513a078bb4d3bac47f3abe6facbd))
* **page:** draw a desk's page with the parts of All ([#291](https://github.com/agent-of-empires/plugin-desks/issues/291)) ([4b2d7a2](https://github.com/agent-of-empires/plugin-desks/commit/4b2d7a20506702594e181ea1346482af12ce64dc))
* questions on draft cards, a final drafts file, and a mark for changed drafts ([#286](https://github.com/agent-of-empires/plugin-desks/issues/286)) ([3d303d6](https://github.com/agent-of-empires/plugin-desks/commit/3d303d6bd903b1642584a655ee10e6c6d9fbae25))


### Bug Fixes

* **page:** a copied block keeps the text it shows ([#292](https://github.com/agent-of-empires/plugin-desks/issues/292)) ([dcc0dd3](https://github.com/agent-of-empires/plugin-desks/commit/dcc0dd38a68d4101ceff73200c89bc1455fa2ab7))
* send due wake-up messages after a missed Idle, and fewer that say little ([#284](https://github.com/agent-of-empires/plugin-desks/issues/284)) ([c756e62](https://github.com/agent-of-empires/plugin-desks/commit/c756e62f0a4de731f7c6d0981215168d1f29e23b))

## [0.25.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.24.0...v0.25.0) (2026-12-29)


### Features

* **page:** reply to and reopen queued/done cards ([#268](https://github.com/agent-of-empires/plugin-desks/issues/268)) ([1dbca38](https://github.com/agent-of-empires/plugin-desks/commit/1dbca3814fbdede690ac03bfb1372cfa1edda722))


### Bug Fixes

* **phone:** use valid push tags for answers and late promises ([#272](https://github.com/agent-of-empires/plugin-desks/issues/272)) ([8096252](https://github.com/agent-of-empires/plugin-desks/commit/8096252b16610698b50475dd8aaefe2da72031cf))

## [0.24.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.23.1...v0.24.0) (2026-12-28)


### Features

* choose a desk's agent and model from lists ([#264](https://github.com/agent-of-empires/plugin-desks/issues/264)) ([5a68bc0](https://github.com/agent-of-empires/plugin-desks/commit/5a68bc06ab30494315e5af2bfdc4eefe888e4666))
* offer aoe's agents, models and profiles in a new desk's setup ([#265](https://github.com/agent-of-empires/plugin-desks/issues/265)) ([38b8647](https://github.com/agent-of-empires/plugin-desks/commit/38b86474264ce228987862d73f79fb3e1cd5995c))
* open All from the title on the home page ([#261](https://github.com/agent-of-empires/plugin-desks/issues/261)) ([9ec04f9](https://github.com/agent-of-empires/plugin-desks/commit/9ec04f9bb676de7317abd86235243ac44acd1a5a))

## [0.23.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.23.0...v0.23.1) (2026-12-28)


### Bug Fixes

* **desk:** detect and brief a new session ahead of the waiting ticks ([#251](https://github.com/agent-of-empires/plugin-desks/issues/251)) ([defc518](https://github.com/agent-of-empires/plugin-desks/commit/defc518d1f1a7deb0737d5b6fbd0d6300c377572))
* say in the disk notices that no new work session starts ([#254](https://github.com/agent-of-empires/plugin-desks/issues/254)) ([dc61da0](https://github.com/agent-of-empires/plugin-desks/commit/dc61da0902100f16c618f7a1dae0dd7089500641))


### Performance

* **desk:** read less from aoe and GitHub each round ([#252](https://github.com/agent-of-empires/plugin-desks/issues/252)) ([25a0392](https://github.com/agent-of-empires/plugin-desks/commit/25a0392a04b581e453dca971497b8172e0b41510))

## [0.23.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.22.3...v0.23.0) (2026-12-28)


### Features

* choose the first desks from tiles ([#243](https://github.com/agent-of-empires/plugin-desks/issues/243)) ([5780308](https://github.com/agent-of-empires/plugin-desks/commit/5780308c0d7dcb450e03076ef73df5963b6167d6))
* **desks:** add per-desk orchestrator agent and model overrides ([#114](https://github.com/agent-of-empires/plugin-desks/issues/114)) ([a009bd8](https://github.com/agent-of-empires/plugin-desks/commit/a009bd8b1d3d9d6bbf2cb233124c7e05043758e4))
* say until when no pull request is read ([#246](https://github.com/agent-of-empires/plugin-desks/issues/246)) ([7865027](https://github.com/agent-of-empires/plugin-desks/commit/78650275de7e23941de0c507578352f039848c6f))
* show the setup of a desk as one card ([#225](https://github.com/agent-of-empires/plugin-desks/issues/225)) ([e35daef](https://github.com/agent-of-empires/plugin-desks/commit/e35daef4d6db5ecfe456d3ad802bba408c6274c0))


### Bug Fixes

* close the question to remove a desk when another desk opens ([#245](https://github.com/agent-of-empires/plugin-desks/issues/245)) ([d1f4583](https://github.com/agent-of-empires/plugin-desks/commit/d1f45834cc2e9e9af04de8cf9b28dfc4d9147d13))
* point to the desk's own agent when its session can't start ([#247](https://github.com/agent-of-empires/plugin-desks/issues/247)) ([8b3bfb3](https://github.com/agent-of-empires/plugin-desks/commit/8b3bfb369ab09bc4947296e058b68e2482ee2356))
* say in two more terminal places that no pull request is read ([#248](https://github.com/agent-of-empires/plugin-desks/issues/248)) ([ca757f8](https://github.com/agent-of-empires/plugin-desks/commit/ca757f8dc9c3f4821a5d8b1faad58da947f81e01))
* say that no new work session starts while no pull request is read ([#249](https://github.com/agent-of-empires/plugin-desks/issues/249)) ([bfdedaa](https://github.com/agent-of-empires/plugin-desks/commit/bfdedaa9c87a13472961c88b8174599212cde61d))

## [0.22.3](https://github.com/agent-of-empires/plugin-desks/compare/v0.22.2...v0.22.3) (2026-12-27)


### Bug Fixes

* **desk:** refuse done and dropped as item stages ([#235](https://github.com/agent-of-empires/plugin-desks/issues/235)) ([4768035](https://github.com/agent-of-empires/plugin-desks/commit/4768035a66a3cf6c4edda9c0ecea8098ff6f714b))
* **desks:** tell a session still in setup what changed in its brief ([#241](https://github.com/agent-of-empires/plugin-desks/issues/241)) ([1d7c177](https://github.com/agent-of-empires/plugin-desks/commit/1d7c17701f555b8414fcbda7c86f8d03d6b0b283))

## [0.22.2](https://github.com/agent-of-empires/plugin-desks/compare/v0.22.1...v0.22.2) (2026-12-27)


### Bug Fixes

* wait out GitHub's request limit, and warn of a fast fall ([#236](https://github.com/agent-of-empires/plugin-desks/issues/236)) ([6a76f9f](https://github.com/agent-of-empires/plugin-desks/commit/6a76f9f857b04c39d9615bc441baff587c924852))

## [0.22.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.22.0...v0.22.1) (2026-12-26)


### Bug Fixes

* give the All page's buttons a border ([#222](https://github.com/agent-of-empires/plugin-desks/issues/222)) ([edd1b05](https://github.com/agent-of-empires/plugin-desks/commit/edd1b05e9d1afc5337fea9297efd7fc121b74da1))
* let an item drop its pr or issue number ([#221](https://github.com/agent-of-empires/plugin-desks/issues/221)) ([02e2f87](https://github.com/agent-of-empires/plugin-desks/commit/02e2f870533df7ec11a158b6299bc1ddf609d120))
* show a row's current note before its last answer ([#224](https://github.com/agent-of-empires/plugin-desks/issues/224)) ([8d49b52](https://github.com/agent-of-empires/plugin-desks/commit/8d49b524d971e1eba81672ba56285592eca0c554))

## [0.22.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.21.1...v0.22.0) (2026-12-26)


### Features

* **desk:** show how far the setup of a desk is ([#218](https://github.com/agent-of-empires/plugin-desks/issues/218)) ([b9bb516](https://github.com/agent-of-empires/plugin-desks/commit/b9bb516f2596aaee10ba0deb6ca681098f324510))
* **page:** put the Ask buttons in the box and list your messages ([#217](https://github.com/agent-of-empires/plugin-desks/issues/217)) ([ed51f61](https://github.com/agent-of-empires/plugin-desks/commit/ed51f611e834bb82df0921f557795f72d1bbbeed))
* **page:** show All desks as one wide list with status and time ([#215](https://github.com/agent-of-empires/plugin-desks/issues/215)) ([4edf20a](https://github.com/agent-of-empires/plugin-desks/commit/4edf20ac618227619c33b7d5811008bba7031c8c))
* **page:** tidy Manage desks, with one status per desk and a menu ([#214](https://github.com/agent-of-empires/plugin-desks/issues/214)) ([b5b8618](https://github.com/agent-of-empires/plugin-desks/commit/b5b861888bf26812982b5339f5b896a22ff94269))


### Bug Fixes

* **page:** keep answers, "Sent." and open boxes in sight ([#220](https://github.com/agent-of-empires/plugin-desks/issues/220)) ([42fca13](https://github.com/agent-of-empires/plugin-desks/commit/42fca133bce8178ebcba634d70f409a457ba486f))

## [0.21.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.21.0...v0.21.1) (2026-12-26)


### Bug Fixes

* **page:** always show a card's whole text ([#213](https://github.com/agent-of-empires/plugin-desks/issues/213)) ([e848259](https://github.com/agent-of-empires/plugin-desks/commit/e84825999933b0c7492932be9fbc27da1b168ce9))
* **page:** keep the box you type in when the phone is folded or unfolded ([#206](https://github.com/agent-of-empires/plugin-desks/issues/206)) ([c996fcf](https://github.com/agent-of-empires/plugin-desks/commit/c996fcfd7a54c895ab762df4ed394db1bda164ef))
* **page:** keep the desk's top row on one line and drop the hide-list button ([#211](https://github.com/agent-of-empires/plugin-desks/issues/211)) ([96743a7](https://github.com/agent-of-empires/plugin-desks/commit/96743a73c65ae65d326d33fbdc4af47af441318b))
* **page:** let message boxes grow with their text and give the Ask box more room ([#208](https://github.com/agent-of-empires/plugin-desks/issues/208)) ([af45db9](https://github.com/agent-of-empires/plugin-desks/commit/af45db9c99d343d49fe1a02aae1708be1a0ed6e7))
* **page:** open a desk's orchestrator in one press ([#210](https://github.com/agent-of-empires/plugin-desks/issues/210)) ([829cd3b](https://github.com/agent-of-empires/plugin-desks/commit/829cd3b634c81521d56387075462357fdc7b802f))
* **page:** show the attach button only while a text box is open ([#207](https://github.com/agent-of-empires/plugin-desks/issues/207)) ([19dc851](https://github.com/agent-of-empires/plugin-desks/commit/19dc8514acdcc7bbef5c032d00a4ac2767b8b356))
* show "Asks" on a row only for a question ([#212](https://github.com/agent-of-empires/plugin-desks/issues/212)) ([3f627c2](https://github.com/agent-of-empires/plugin-desks/commit/3f627c20a0e0deac1cbdb633f286ad1ea90d1c0d))

## [0.21.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.20.1...v0.21.0) (2026-12-26)


### Features

* **page:** keyboard navigation with focus follow and shortcut help ([#113](https://github.com/agent-of-empires/plugin-desks/issues/113)) ([a90119e](https://github.com/agent-of-empires/plugin-desks/commit/a90119ee8e0091b31df4b917530b231972f27081))


### Bug Fixes

* derive session lifecycle state and keep item.session on the newest live session ([#138](https://github.com/agent-of-empires/plugin-desks/issues/138)) ([#152](https://github.com/agent-of-empires/plugin-desks/issues/152)) ([bf664de](https://github.com/agent-of-empires/plugin-desks/commit/bf664debecf8e6628637a8e1bed62b59c1c60124))
* **page:** keep the open card on All when Escape is pressed ([#205](https://github.com/agent-of-empires/plugin-desks/issues/205)) ([3fbe8b1](https://github.com/agent-of-empires/plugin-desks/commit/3fbe8b169fac5574035b48268866b8dbc0754f7d))
* show each row's last answer and time in both views ([#132](https://github.com/agent-of-empires/plugin-desks/issues/132)) ([#148](https://github.com/agent-of-empires/plugin-desks/issues/148)) ([480e8bb](https://github.com/agent-of-empires/plugin-desks/commit/480e8bb2048a7f91cc12f4d0a1fe5781c15a73ac))

## [0.20.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.20.0...v0.20.1) (2026-12-24)


### Bug Fixes

* give the text in a message box its full width ([#192](https://github.com/agent-of-empires/plugin-desks/issues/192)) ([fa766ab](https://github.com/agent-of-empires/plugin-desks/commit/fa766abdeee6722434310ecbaace43132176b13b))

## [0.20.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.19.1...v0.20.0) (2026-12-24)


### Features

* answer a question card at its foot, with numbered questions and a count ([#190](https://github.com/agent-of-empires/plugin-desks/issues/190)) ([b7033b8](https://github.com/agent-of-empires/plugin-desks/commit/b7033b83f59d1959c0ec643079a3910cb84a2918))
* attach files to a question or a reply ([#188](https://github.com/agent-of-empires/plugin-desks/issues/188)) ([fde0867](https://github.com/agent-of-empires/plugin-desks/commit/fde08676b762e6230dd0b81f926d504a198761cb))
* put the plus and the microphone in soft circles ([#191](https://github.com/agent-of-empires/plugin-desks/issues/191)) ([bc02ecd](https://github.com/agent-of-empires/plugin-desks/commit/bc02ecd63ee443488c22cc105a0b04197dbe9990))

## [0.19.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.19.0...v0.19.1) (2026-12-23)


### Bug Fixes

* approve new desk instructions only on a page that shows the change ([#184](https://github.com/agent-of-empires/plugin-desks/issues/184)) ([cf7a871](https://github.com/agent-of-empires/plugin-desks/commit/cf7a8710494d185cc55c68ace81e91ed318b8c49))
* keep and show none of what aoe printed of a failed create ([#185](https://github.com/agent-of-empires/plugin-desks/issues/185)) ([a62d988](https://github.com/agent-of-empires/plugin-desks/commit/a62d98846fb2d9fb51d5dc5ec970c352e07153b4))


### Performance

* **desks:** page the state reply, slim ended items and compact desk.json ([#140](https://github.com/agent-of-empires/plugin-desks/issues/140)) ([e84f33f](https://github.com/agent-of-empires/plugin-desks/commit/e84f33fb31136a277e25b4e1771060bbb2cf7b65))

## [0.19.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.18.0...v0.19.0) (2026-12-23)


### Features

* a change to the desk instructions is a card ([#176](https://github.com/agent-of-empires/plugin-desks/issues/176)) ([8bbda63](https://github.com/agent-of-empires/plugin-desks/commit/8bbda63ad7dbc4df17b0c4392da12ed4acbac57f))
* give the desks a row of their own in aoe's terminal interface ([#178](https://github.com/agent-of-empires/plugin-desks/issues/178)) ([51f1822](https://github.com/agent-of-empires/plugin-desks/commit/51f1822a7623b06f75dd52315a2a076e1f57663e))

## [0.18.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.17.1...v0.18.0) (2026-12-23)


### Features

* batch the notifications about cards ([#173](https://github.com/agent-of-empires/plugin-desks/issues/173)) ([3743374](https://github.com/agent-of-empires/plugin-desks/commit/3743374256a66343172340f8704ecbfc5f45b798))
* **brief:** ask less, and hand long work to sessions ([#170](https://github.com/agent-of-empires/plugin-desks/issues/170)) ([d617f2d](https://github.com/agent-of-empires/plugin-desks/commit/d617f2d10000c55c89d5cc0847553ccf5b2524e2))
* labels on cards, and one answer to the cards of a label ([#172](https://github.com/agent-of-empires/plugin-desks/issues/172)) ([fffbcf7](https://github.com/agent-of-empires/plugin-desks/commit/fffbcf7d8e9a223f4990e0eb42b7252894fa33b4))


### Bug Fixes

* **page:** keep the box you type in when the keyboard opens on a wide foldable ([#174](https://github.com/agent-of-empires/plugin-desks/issues/174)) ([cac5d24](https://github.com/agent-of-empires/plugin-desks/commit/cac5d241745c851460b92950a607258b3eaa0eb8))

## [0.17.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.17.0...v0.17.1) (2026-12-23)


### Bug Fixes

* **page:** open a picture in a card's text full screen ([#167](https://github.com/agent-of-empires/plugin-desks/issues/167)) ([1fa2cff](https://github.com/agent-of-empires/plugin-desks/commit/1fa2cfff1a5089943a108c44f37eabf443e31f48))

## [0.17.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.16.0...v0.17.0) (2026-12-23)


### Features

* **page:** give each desk a page of its own ([#164](https://github.com/agent-of-empires/plugin-desks/issues/164)) ([73cc5c4](https://github.com/agent-of-empires/plugin-desks/commit/73cc5c4ba2199fb5894f4f45fff21386a88f0562))

## [0.16.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.15.0...v0.16.0) (2026-12-23)


### Features

* **page:** swipe between desks on the phone ([#162](https://github.com/agent-of-empires/plugin-desks/issues/162)) ([58680cc](https://github.com/agent-of-empires/plugin-desks/commit/58680cc6a6e3db755f7f300af4218c39bb89b579))

## [0.15.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.14.0...v0.15.0) (2026-12-23)


### Features

* **page:** a card starts with its title, and Undo has a row of its own ([#159](https://github.com/agent-of-empires/plugin-desks/issues/159)) ([73d0fdf](https://github.com/agent-of-empires/plugin-desks/commit/73d0fdf06c81aab017e61ff9f3586f51ff58925a))
* **page:** give the last card the same Undo banner ([#154](https://github.com/agent-of-empires/plugin-desks/issues/154)) ([b28395e](https://github.com/agent-of-empires/plugin-desks/commit/b28395e8f9d3796355f60ae06b088604c4cb81e9))
* **page:** send what you dictate with one press, in aoe's own row ([#156](https://github.com/agent-of-empires/plugin-desks/issues/156)) ([00403a8](https://github.com/agent-of-empires/plugin-desks/commit/00403a84f6531041bf1320e119dbce272fc3791c))
* **page:** show the next card on All, and the work only when nothing waits ([#147](https://github.com/agent-of-empires/plugin-desks/issues/147)) ([d724412](https://github.com/agent-of-empires/plugin-desks/commit/d72441216402b7d39fe46f71e99c4e3f49f2e155))


### Bug Fixes

* answer a card whose session is gone, and show pictures without one ([#146](https://github.com/agent-of-empires/plugin-desks/issues/146)) ([3f87352](https://github.com/agent-of-empires/plugin-desks/commit/3f87352cbfc2ddab4f6ee5c610bb2e045481381f))
* **page:** keep the keyboard's place when a card folds the list ([#160](https://github.com/agent-of-empires/plugin-desks/issues/160)) ([7795ea3](https://github.com/agent-of-empires/plugin-desks/commit/7795ea396e7e2ffd97800a51200a98f1b8f1b2ee))

## [0.14.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.13.0...v0.14.0) (2026-12-22)


### Features

* **page:** open the next card at once, with an Undo banner ([#143](https://github.com/agent-of-empires/plugin-desks/issues/143)) ([e2e6081](https://github.com/agent-of-empires/plugin-desks/commit/e2e60814bec02f592d2555d94b5d6e4d95d3d8fa))

## [0.13.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.12.0...v0.13.0) (2026-12-22)


### Features

* message the desks, all or some ([#120](https://github.com/agent-of-empires/plugin-desks/issues/120)) ([a0d2131](https://github.com/agent-of-empires/plugin-desks/commit/a0d213101c432a52cfd60cf166c5c04c617adf57))
* **page:** download a desk's instructions as Markdown ([#122](https://github.com/agent-of-empires/plugin-desks/issues/122)) ([8da2602](https://github.com/agent-of-empires/plugin-desks/commit/8da2602b38bc1a93abb27cc4b521fe0af56c25c9))
* **page:** keep a card's answer in view, at the top on a desktop ([#126](https://github.com/agent-of-empires/plugin-desks/issues/126)) ([2f4bfca](https://github.com/agent-of-empires/plugin-desks/commit/2f4bfcae97744266811e79dd094e9c52da092071))


### Bug Fixes

* keep orchestrators out of the sandbox ([#131](https://github.com/agent-of-empires/plugin-desks/issues/131)) ([dbecc47](https://github.com/agent-of-empires/plugin-desks/commit/dbecc477cc21d475cc934a90aec653ebb36e0274))
* **page:** hide a field's own cursor while words are dictated ([#130](https://github.com/agent-of-empires/plugin-desks/issues/130)) ([3cc01d0](https://github.com/agent-of-empires/plugin-desks/commit/3cc01d09c3252e9ba83a1ca77ccfef96846a3c69))

## [0.12.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.11.2...v0.12.0) (2026-12-22)


### Features

* drop the session limit, and cut the desks' settings from ten to four ([#117](https://github.com/agent-of-empires/plugin-desks/issues/117)) ([cdcf49c](https://github.com/agent-of-empires/plugin-desks/commit/cdcf49cc83bdee7511aeacc9d329bfac9d964751))
* hold an answer two seconds, with Undo where its buttons were ([#115](https://github.com/agent-of-empires/plugin-desks/issues/115)) ([db5a8ce](https://github.com/agent-of-empires/plugin-desks/commit/db5a8ce18bb216b41b72a9e62549266ce6ab01f5))
* **page:** dictate in the desks' text boxes ([#116](https://github.com/agent-of-empires/plugin-desks/issues/116)) ([422ffeb](https://github.com/agent-of-empires/plugin-desks/commit/422ffebdef8a8c89eaee327eca495980dc20ffba))


### Bug Fixes

* resolve a short PR reference to the item's own repository ([#119](https://github.com/agent-of-empires/plugin-desks/issues/119)) ([20ad25c](https://github.com/agent-of-empires/plugin-desks/commit/20ad25c07ed0a9d7b13f7d9ff16d03c049ef66d2))

## [0.11.2](https://github.com/agent-of-empires/plugin-desks/compare/v0.11.1...v0.11.2) (2026-12-21)


### Bug Fixes

* a fresh ACP orchestrator reads Idle, and old orchestrator folders move to the desk's name ([#107](https://github.com/agent-of-empires/plugin-desks/issues/107)) ([d0aa041](https://github.com/agent-of-empires/plugin-desks/commit/d0aa041c273ec3ff656be62c954e5e6c83200707))

## [0.11.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.11.0...v0.11.1) (2026-12-21)


### Bug Fixes

* drop an item's "needs you" stage when its card closes ([#108](https://github.com/agent-of-empires/plugin-desks/issues/108)) ([32da7f5](https://github.com/agent-of-empires/plugin-desks/commit/32da7f5af92da6836a056e564f77fea750c838d1))

## [0.11.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.10.0...v0.11.0) (2026-12-20)


### Features

* give the desk page the width of a desktop ([#96](https://github.com/agent-of-empires/plugin-desks/issues/96)) ([f1680be](https://github.com/agent-of-empires/plugin-desks/commit/f1680beddfff94cf93408364b72ab293ede8eda3))
* let the maintainer rename a desk ([#103](https://github.com/agent-of-empires/plugin-desks/issues/103)) ([d57daad](https://github.com/agent-of-empires/plugin-desks/commit/d57daad14f5f5fb0a614e8a80ef6d33441fd0272))
* let the orchestrator ask for a new desk's repositories ([#100](https://github.com/agent-of-empires/plugin-desks/issues/100)) ([a49fcf6](https://github.com/agent-of-empires/plugin-desks/commit/a49fcf6cdf7809114b6896fe98d9557f67eb0d64))
* opt-in ACP view for desk orchestrators, global setting, per-desk choice and convert ([#91](https://github.com/agent-of-empires/plugin-desks/issues/91)) ([39af626](https://github.com/agent-of-empires/plugin-desks/commit/39af6267461cbb87d0e0dd2732b8229e69f1d0ef))
* show each desk on aoe's homepage and answer short cards there ([#97](https://github.com/agent-of-empires/plugin-desks/issues/97)) ([5371ce6](https://github.com/agent-of-empires/plugin-desks/commit/5371ce623f246d74a223795f3edfb2ad294243c1))
* show what happened last on a calm desk, and keep the list to a line beside a session ([#99](https://github.com/agent-of-empires/plugin-desks/issues/99)) ([8bf1b8f](https://github.com/agent-of-empires/plugin-desks/commit/8bf1b8f8655ea28b9e9ca15a219c693be7c5e63b))


### Bug Fixes

* stop after two sessions that end on their brief ([#101](https://github.com/agent-of-empires/plugin-desks/issues/101)) ([3daf33e](https://github.com/agent-of-empires/plugin-desks/commit/3daf33ece3703e6e9360b85986fd82446deda3c5))

## [0.10.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.9.0...v0.10.0) (2026-12-20)


### Features

* show the pictures of a card's text ([#95](https://github.com/agent-of-empires/plugin-desks/issues/95)) ([e0285f5](https://github.com/agent-of-empires/plugin-desks/commit/e0285f509285aba16195c7ebc1b7662af9069a0b))
* take long text in every box and never cut it ([#92](https://github.com/agent-of-empires/plugin-desks/issues/92)) ([f4e9d54](https://github.com/agent-of-empires/plugin-desks/commit/f4e9d5438af70ec261a2d49075929a160532581a))


### Bug Fixes

* let the browser open a card's links and sessions where aoe allows it ([#94](https://github.com/agent-of-empires/plugin-desks/issues/94)) ([7ee0c7d](https://github.com/agent-of-empires/plugin-desks/commit/7ee0c7d49ac37fea48da62911bfbe8693ac1200d))

## [0.9.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.8.0...v0.9.0) (2026-12-20)


### Features

* load the page's new version after an update ([#89](https://github.com/agent-of-empires/plugin-desks/issues/89)) ([e4e538a](https://github.com/agent-of-empires/plugin-desks/commit/e4e538a65fe6414d112837821c94f34b0a7c31eb))
* wake the orchestrator less often ([#87](https://github.com/agent-of-empires/plugin-desks/issues/87)) ([44e669f](https://github.com/agent-of-empires/plugin-desks/commit/44e669f3057797090e7284606341f8ebeb627b32))

## [0.8.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.7.1...v0.8.0) (2026-12-20)


### Features

* select and copy text with the mouse in the terminal view ([#86](https://github.com/agent-of-empires/plugin-desks/issues/86)) ([601ccd5](https://github.com/agent-of-empires/plugin-desks/commit/601ccd5a6dac3443e920fb95fba9bd02ac946fe9))
* take the compile line out ([#85](https://github.com/agent-of-empires/plugin-desks/issues/85)) ([7f67876](https://github.com/agent-of-empires/plugin-desks/commit/7f6787641541cf2df20e8963c7d5e1d39cc97378))


### Bug Fixes

* name each orchestrator's folder after its desk ([#82](https://github.com/agent-of-empires/plugin-desks/issues/82)) ([cff8938](https://github.com/agent-of-empires/plugin-desks/commit/cff8938a75f853c5efc7131ef688ac4125724113))
* one Ask and a Session button in the phone's card bar ([#84](https://github.com/agent-of-empires/plugin-desks/issues/84)) ([8b9fc04](https://github.com/agent-of-empires/plugin-desks/commit/8b9fc04f6eca209c0ff7d273fb1cc21322024d6e))

## [0.7.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.7.0...v0.7.1) (2026-12-19)


### Bug Fixes

* send a question once while the key is held or the request is repeated ([#78](https://github.com/agent-of-empires/plugin-desks/issues/78)) ([93acd29](https://github.com/agent-of-empires/plugin-desks/commit/93acd29d0a550dffb0eb70d2e54d5ff8eed76d14))

## [0.7.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.6.0...v0.7.0) (2026-12-19)


### Features

* keep one compile line for all desks ([#75](https://github.com/agent-of-empires/plugin-desks/issues/75)) ([a151f15](https://github.com/agent-of-empires/plugin-desks/commit/a151f15bb2cdd67fe74c6d66678eed25887fa799))
* keep the PR line on a card to what needs doing now ([#74](https://github.com/agent-of-empires/plugin-desks/issues/74)) ([4b9480e](https://github.com/agent-of-empires/plugin-desks/commit/4b9480e7fd19364e140f2d7ff8e5b6470572c607))
* **page:** show a box per desk with quick actions on the phone's All page ([#67](https://github.com/agent-of-empires/plugin-desks/issues/67)) ([37ba3cd](https://github.com/agent-of-empires/plugin-desks/commit/37ba3cd846e3c7e06d3505726d0274d6e1c1c4f0))
* record merge approvals, and wake the orchestrator when an approved PR can merge ([#71](https://github.com/agent-of-empires/plugin-desks/issues/71)) ([90a92c2](https://github.com/agent-of-empires/plugin-desks/commit/90a92c29fedd585bae3fe66f110ad6597525bb84))
* show when work is due and what it waits for ([#73](https://github.com/agent-of-empires/plugin-desks/issues/73)) ([d0c6cf0](https://github.com/agent-of-empires/plugin-desks/commit/d0c6cf0c8fe5e605e5b710f40b4c605df8ecd9b3))
* tell the orchestrator where an item's words contradict what the desk knows ([#72](https://github.com/agent-of-empires/plugin-desks/issues/72)) ([74a6033](https://github.com/agent-of-empires/plugin-desks/commit/74a6033aaeb1de46e9e973e09e0c0435e1116860))
* watch every PR of an item, and keep review findings open until answered ([#70](https://github.com/agent-of-empires/plugin-desks/issues/70)) ([4687fe0](https://github.com/agent-of-empires/plugin-desks/commit/4687fe013d96b5d65b80bf1aaff9ce9c9ab74224))


### Bug Fixes

* keep a running build on the compile line until it is over ([#77](https://github.com/agent-of-empires/plugin-desks/issues/77)) ([fb567be](https://github.com/agent-of-empires/plugin-desks/commit/fb567be9bdac8c04490418e49b932f9b85bc18cf))
* keep the orchestrator's memory whole, and see READY and SLOT lines ([#68](https://github.com/agent-of-empires/plugin-desks/issues/68)) ([69d869d](https://github.com/agent-of-empires/plugin-desks/commit/69d869da10d34e11691d06f46bf333f721f3a87d))
* never call an approved PR ready while something on it is unread ([#76](https://github.com/agent-of-empires/plugin-desks/issues/76)) ([9350422](https://github.com/agent-of-empires/plugin-desks/commit/9350422d43e943ef6814e87805f02476f25b85d6))

## [0.6.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.5.0...v0.6.0) (2026-12-19)


### Features

* **page:** fold a card's drafts and History, and show Ask beside a desk's status ([#65](https://github.com/agent-of-empires/plugin-desks/issues/65)) ([8dc9d46](https://github.com/agent-of-empires/plugin-desks/commit/8dc9d46be1930a5393f686700a41de29226d077d))

## [0.5.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.4.0...v0.5.0) (2026-12-19)


### Features

* **terminal:** light what a click would open under the mouse ([#63](https://github.com/agent-of-empires/plugin-desks/issues/63)) ([b9a3181](https://github.com/agent-of-empires/plugin-desks/commit/b9a318181aedeb872ca770ebbb94e87c47fc29cd))

## [0.4.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.3.3...v0.4.0) (2026-12-18)


### Features

* answer cards, undo and ask from the terminal view ([#60](https://github.com/agent-of-empires/plugin-desks/issues/60)) ([15de786](https://github.com/agent-of-empires/plugin-desks/commit/15de786efee5b733a817729383f8e97251e9ef0e))
* open Manage desks from All only, and say something nice when nothing waits ([#58](https://github.com/agent-of-empires/plugin-desks/issues/58)) ([71445e3](https://github.com/agent-of-empires/plugin-desks/commit/71445e3ddfa01d96af3d9b1ceaeaaeebf5a647cb))
* run the desks from the terminal view ([#61](https://github.com/agent-of-empires/plugin-desks/issues/61)) ([f56faa9](https://github.com/agent-of-empires/plugin-desks/commit/f56faa9bb2f89ecaf2c1118e53f00c7a2271d713))

## [0.3.3](https://github.com/agent-of-empires/plugin-desks/compare/v0.3.2...v0.3.3) (2026-12-18)


### Bug Fixes

* keep the page's controls clear of an iPhone's home indicator ([#56](https://github.com/agent-of-empires/plugin-desks/issues/56)) ([fad1570](https://github.com/agent-of-empires/plugin-desks/commit/fad15705d067fc3f1eb7801171c606a8196e3c89))

## [0.3.2](https://github.com/agent-of-empires/plugin-desks/compare/v0.3.1...v0.3.2) (2026-12-18)


### Bug Fixes

* keep orchestrators over equal defaults, and make answers in the terminal view clear ([#54](https://github.com/agent-of-empires/plugin-desks/issues/54)) ([88ff26c](https://github.com/agent-of-empires/plugin-desks/commit/88ff26c27e869bce167b9fcbb1e05c165e64f2c9))

## [0.3.1](https://github.com/agent-of-empires/plugin-desks/compare/v0.3.0...v0.3.1) (2026-12-18)


### Bug Fixes

* answer only a question asked of the desk with its item's card ([#52](https://github.com/agent-of-empires/plugin-desks/issues/52)) ([1417276](https://github.com/agent-of-empires/plugin-desks/commit/1417276ccade5ea036ab34a17af685743e4763c9))

## [0.3.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.2.0...v0.3.0) (2026-12-18)


### Features

* ask a desk's orchestrator from All and from its page ([#50](https://github.com/agent-of-empires/plugin-desks/issues/50)) ([4a4e31c](https://github.com/agent-of-empires/plugin-desks/commit/4a4e31ca09d2d2b1a3702ced9821d81a172ceb29))

## [0.2.0](https://github.com/agent-of-empires/plugin-desks/compare/v0.1.0...v0.2.0) (2026-12-18)


### Features

* add the core features the Review desk declares ([3d20824](https://github.com/agent-of-empires/plugin-desks/commit/3d20824cb3bab7e672e2ee3502cb35e19e18206c))
* add the Desks page with a desk switcher, a combined Home and the chooser ([e2abeeb](https://github.com/agent-of-empires/plugin-desks/commit/e2abeeb1c0ab3a0deb7363d66264d0a920685bdb))
* add the Review desk to the Desks plugin ([fc517bf](https://github.com/agent-of-empires/plugin-desks/commit/fc517bf54d6806913553d6540735d257d0830137))
* ask the orchestrator about a card ([#35](https://github.com/agent-of-empires/plugin-desks/issues/35)) ([a01b874](https://github.com/agent-of-empires/plugin-desks/commit/a01b874cf9604c07926df87af52062080cce907c))
* ask with question forms, hand over tasks and post item updates ([e74c25b](https://github.com/agent-of-empires/plugin-desks/commit/e74c25bf051d5df63832ae6074d60dafeb9f125c))
* brief the orchestrators on item context and card HTML ([c7ef01a](https://github.com/agent-of-empires/plugin-desks/commit/c7ef01a3b1ea14ca0c014acc3b3fc4a8fa3df1f3))
* brief the orchestrators on stacks, GitHub chore cards and item.end ([8649a53](https://github.com/agent-of-empires/plugin-desks/commit/8649a538d183f54eb3b3779f530191dfa18765ef))
* build desk_core and the Build desk worker on it ([ab67fa5](https://github.com/agent-of-empires/plugin-desks/commit/ab67fa5edef7249a27af0660d69fb2f261b216af))
* carry the clicked button's label and the aside flag to the page ([de6a16a](https://github.com/agent-of-empires/plugin-desks/commit/de6a16a9abd4540504d646f619e38a722c32611f))
* design a desk of your own, and edit it later ([#19](https://github.com/agent-of-empires/plugin-desks/issues/19)) ([6dada13](https://github.com/agent-of-empires/plugin-desks/commit/6dada133ce05fe11f907f66fbe4f78609bf40120))
* five stages and the desks' lessons in the starters ([#34](https://github.com/agent-of-empires/plugin-desks/issues/34)) ([0c2fadf](https://github.com/agent-of-empires/plugin-desks/commit/0c2fadfd3d5b48a1b37681a9783b5118bfdf79c2))
* give every item a context and ask for it before a card ([ee48ba6](https://github.com/agent-of-empires/plugin-desks/commit/ee48ba634787b6a43602ef873582ccc285a1b0cb))
* hold sandboxed sessions back while the container VM's disk is low ([#21](https://github.com/agent-of-empires/plugin-desks/issues/21)) ([9de7c96](https://github.com/agent-of-empires/plugin-desks/commit/9de7c9624392ba4f24c593346d17e81620d1a38f))
* keep the orchestrator beside the cards ([#7](https://github.com/agent-of-empires/plugin-desks/issues/7)) ([87e03b7](https://github.com/agent-of-empires/plugin-desks/commit/87e03b7557e818a916cbdc780e0a28ce24373335))
* let an item hold several PRs and stacks, and add cards for GitHub chores ([9a84168](https://github.com/agent-of-empires/plugin-desks/commit/9a841683e5d25ea46f203d74899f3a62de32408e))
* let the orchestrator start each session its own way ([4c58a41](https://github.com/agent-of-empires/plugin-desks/commit/4c58a41b54f703bb1ac6410fdf7012204537622d))
* let the orchestrator take on any job and any running session ([5dc93bd](https://github.com/agent-of-empires/plugin-desks/commit/5dc93bdc68039f0f85139996dcd37d283e363965))
* make the page a shared desk page with the Build desk's New work box ([fe69c3e](https://github.com/agent-of-empires/plugin-desks/commit/fe69c3ee33a47413b3412f62b447df051b6a031a))
* new cards notify without a toast in aoe ([#44](https://github.com/agent-of-empires/plugin-desks/issues/44)) ([77f8747](https://github.com/agent-of-empires/plugin-desks/commit/77f87478192666548f6a712c9f9bc0fd44eae57a))
* note brief changes after an update and hand over to a fresh orchestrator ([30b7090](https://github.com/agent-of-empires/plugin-desks/commit/30b7090cfe349fcf63c7ba771fc5b098e44827bc))
* notify the phone about new cards, a switch per desk ([#26](https://github.com/agent-of-empires/plugin-desks/issues/26)) ([cd9d891](https://github.com/agent-of-empires/plugin-desks/commit/cd9d89171af845c3c5cf72af84783041f7aede30))
* one Desks page with an overview, and desks to add, remove and bring back ([#18](https://github.com/agent-of-empires/plugin-desks/issues/18)) ([f50734b](https://github.com/agent-of-empires/plugin-desks/commit/f50734beb85c196ef82c9c7952995f2032563ce9))
* open each desk's page on that desk alone ([88f2b54](https://github.com/agent-of-empires/plugin-desks/commit/88f2b544c64fd98fc3fe7ae930273fd8356950a6))
* open the orchestrator on a click, and list waiting and queued items apart ([#20](https://github.com/agent-of-empires/plugin-desks/issues/20)) ([24d8eb5](https://github.com/agent-of-empires/plugin-desks/commit/24d8eb54154954d50322859b310000941fdd6d9a))
* **page:** a link in a card opens with one click ([#16](https://github.com/agent-of-empires/plugin-desks/issues/16)) ([aa0fe67](https://github.com/agent-of-empires/plugin-desks/commit/aa0fe6740ff84b27ef95484f7f362c0a0c41315a))
* **page:** answer cards and talk to the orchestrator from the page ([558baf1](https://github.com/agent-of-empires/plugin-desks/commit/558baf194fd849d522ae98138ac8389f40651fcf))
* **page:** drop the desk-wide conversation panel ([d5ee1a5](https://github.com/agent-of-empires/plugin-desks/commit/d5ee1a542c7d4816fa9db01413cb2d8a3ae2841c))
* **page:** Fresh orchestrator in the desk status, with a confirm step ([98947a2](https://github.com/agent-of-empires/plugin-desks/commit/98947a29ccf0764c1acd44e334a8f6f2e3154c80))
* **page:** load card pictures by request, and the original on zoom ([#27](https://github.com/agent-of-empires/plugin-desks/issues/27)) ([50e133a](https://github.com/agent-of-empires/plugin-desks/commit/50e133a4560fda8f729c099bc62483da8d8d4440))
* **page:** no notice when the desk instructions change ([#17](https://github.com/agent-of-empires/plugin-desks/issues/17)) ([5785d0c](https://github.com/agent-of-empires/plugin-desks/commit/5785d0ceea4e1276b90f5665092f5791c3c3e4f4))
* **page:** open a desk's orchestrator from All in one click ([#40](https://github.com/agent-of-empires/plugin-desks/issues/40)) ([c851318](https://github.com/agent-of-empires/plugin-desks/commit/c8513188d29a2cf9576aa131da31c3fabeaeb27e))
* **page:** play a card's recordings as video with sound ([#28](https://github.com/agent-of-empires/plugin-desks/issues/28)) ([7299b89](https://github.com/agent-of-empires/plugin-desks/commit/7299b896925a1cf147691227cc28a5205aaeba14))
* **page:** resizable, collapsible card list ([2477944](https://github.com/agent-of-empires/plugin-desks/commit/247794445cc502ad8c540bed19b41076f9420eec))
* **page:** show the disk and GitHub quota warnings as a small badge ([#13](https://github.com/agent-of-empires/plugin-desks/issues/13)) ([ef0e829](https://github.com/agent-of-empires/plugin-desks/commit/ef0e8297d5d91725c5b0810ea4a8e885eb9a0252))
* park items in their own group and show what followed a review ([#5](https://github.com/agent-of-empires/plugin-desks/issues/5)) ([1fd8dee](https://github.com/agent-of-empires/plugin-desks/commit/1fd8dee76630a2103c1a88503b634e64084ae84e))
* put the Build and Review desk pages in the desktop sidebar ([47e7b9e](https://github.com/agent-of-empires/plugin-desks/commit/47e7b9e15eddcd252eb2d064aecd87a6b1f24eab))
* raise stall alerts from a stopped session's pane ([04effba](https://github.com/agent-of-empires/plugin-desks/commit/04effbafeedd45addf61cdde8ca46412c2f90926))
* read the desks in the terminal ([#31](https://github.com/agent-of-empires/plugin-desks/issues/31)) ([b853e64](https://github.com/agent-of-empires/plugin-desks/commit/b853e64538b912fb332ae7c9fad502538f08979a))
* rebuild the desks on one card kind the orchestrator writes ([9bdc5c1](https://github.com/agent-of-empires/plugin-desks/commit/9bdc5c1e6e476e57ae8d1c2efff7464ecf6276ab))
* rename the plugin to agent-of-empires.desks ([#37](https://github.com/agent-of-empires/plugin-desks/issues/37)) ([71f09cc](https://github.com/agent-of-empires/plugin-desks/commit/71f09ccab88a295cc157ef06f41b2b5c333823ad))
* render card HTML through a sanitizer and show the item's context ([82b2521](https://github.com/agent-of-empires/plugin-desks/commit/82b25218712c0391840edb0da1bb09ea14196fe5))
* run every desk that is on in one worker process ([d3e0ead](https://github.com/agent-of-empires/plugin-desks/commit/d3e0ead3d029b4ba086de371035e8c20401e9319))
* sessions post their approved text and report the links ([b009d51](https://github.com/agent-of-empires/plugin-desks/commit/b009d510ed1554e02563a70fe30add43d4a4e3d5))
* shorten the orchestrator briefs and ask for small output ([83d5e61](https://github.com/agent-of-empires/plugin-desks/commit/83d5e61608f116414e4e3fe7de43e3b4eed441f0))
* show a card's pictures and recordings in full ([#15](https://github.com/agent-of-empires/plugin-desks/issues/15)) ([e263104](https://github.com/agent-of-empires/plugin-desks/commit/e2631040f39b6c02f6c69c54d2c06d69a39686fd))
* show a drafted review on a card to edit or skip ([#10](https://github.com/agent-of-empires/plugin-desks/issues/10)) ([23a20b7](https://github.com/agent-of-empires/plugin-desks/commit/23a20b78d452468583d5ff32625820eea53890a3))
* show a review round's replies on one card, each editable ([49030d0](https://github.com/agent-of-empires/plugin-desks/commit/49030d01e5e54059cbf4cd4292ede9a7df54a19d))
* show every desk's progress on the All tab, and open its cards there ([#22](https://github.com/agent-of-empires/plugin-desks/issues/22)) ([abc5571](https://github.com/agent-of-empires/plugin-desks/commit/abc55714ea97f88fa1accf6a158d1e0baddc28a0))
* show question forms, Your tasks and item updates on the page ([a1f17b0](https://github.com/agent-of-empires/plugin-desks/commit/a1f17b09d61fd00ebc583048f83ca9eb911103a6))
* show sessions by harness for spreading work across credits ([9f18570](https://github.com/agent-of-empires/plugin-desks/commit/9f18570a8b03bcbc26032f6af73d5320e61fad1f))
* show the Review desk's cards on the shared page ([7b3175d](https://github.com/agent-of-empires/plugin-desks/commit/7b3175df222eb1314bbae2318e3607cc953edf1c))
* show what a card acts on and an item's PRs on the page ([076b8f5](https://github.com/agent-of-empires/plugin-desks/commit/076b8f57d62b65785f80f0cae66cb21f5f69458d))
* show what a work session stopped for ([#45](https://github.com/agent-of-empires/plugin-desks/issues/45)) ([ddfae96](https://github.com/agent-of-empires/plugin-desks/commit/ddfae9664a9b8978a547d09b738c0bbf091b1898))
* **terminal:** a clear cursor, aoe's colours, and the mouse ([#39](https://github.com/agent-of-empires/plugin-desks/issues/39)) ([caf3c67](https://github.com/agent-of-empires/plugin-desks/commit/caf3c67215ce495498e56ef4187a48f55526f77d))
* turn each desk on and off on its page, kept in its own definition file ([#14](https://github.com/agent-of-empires/plugin-desks/issues/14)) ([b208599](https://github.com/agent-of-empires/plugin-desks/commit/b208599e6c1c75af8a5d87cbcce6dff2f86671e7))
* turn each desk on or off in the plugin's settings ([ebaa227](https://github.com/agent-of-empires/plugin-desks/commit/ebaa227f91dca0b01ca6000c3f8e1b24d4f19d0d))
* watch each item's PR and raise github events ([7f0c280](https://github.com/agent-of-empires/plugin-desks/commit/7f0c280f30951da8a1087801cdb8b01113bfeb78))


### Bug Fixes

* an Idle with no result file wakes the orchestrator at once ([#42](https://github.com/agent-of-empires/plugin-desks/issues/42)) ([0df2167](https://github.com/agent-of-empires/plugin-desks/commit/0df21675355695026369a6326d6dc51773a7d986))
* keep a report on a card still open in its record ([4b76be7](https://github.com/agent-of-empires/plugin-desks/commit/4b76be76887349bad35c8c77073285abbb6d479c))
* keep Python's bytecode out of the installed plugin ([#43](https://github.com/agent-of-empires/plugin-desks/issues/43)) ([fd57f77](https://github.com/agent-of-empires/plugin-desks/commit/fd57f778186e14f197d1b8f11948e37323e019ce))
* page fixes for replies, parked items, PR links, prompts and media ([#9](https://github.com/agent-of-empires/plugin-desks/issues/9)) ([f178743](https://github.com/agent-of-empires/plugin-desks/commit/f17874350047175de03a4240e5fa2dada7e76159))
* **page:** keep every text field clear of the phone's keyboard ([#30](https://github.com/agent-of-empires/plugin-desks/issues/30)) ([8fb33e4](https://github.com/agent-of-empires/plugin-desks/commit/8fb33e4f891d3a8b4d20f513da90009a92256b08))
* **page:** open aoe's drawer with a swipe, and match its color on a phone ([#23](https://github.com/agent-of-empires/plugin-desks/issues/23)) ([db8bd00](https://github.com/agent-of-empires/plugin-desks/commit/db8bd0070c80e8a82de341c83fa02ca954fd791d))
* **page:** remove the pop-up after an answer ([#24](https://github.com/agent-of-empires/plugin-desks/issues/24)) ([8ecb1c0](https://github.com/agent-of-empires/plugin-desks/commit/8ecb1c01c8f43b17cfbf0733231b39abaef8dbe2))
* **page:** type in a sheet above the phone's keyboard ([#32](https://github.com/agent-of-empires/plugin-desks/issues/32)) ([6e5044c](https://github.com/agent-of-empires/plugin-desks/commit/6e5044caef5d971fb847c377c4a3126990ac1409))
* publish the page to the slot id the manifest declares ([0cd69ec](https://github.com/agent-of-empires/plugin-desks/commit/0cd69ecd99e5831e26353f905207420ed10238d4))
* refer to the maintainer neutrally in the orchestrator brief ([56a66d4](https://github.com/agent-of-empires/plugin-desks/commit/56a66d474656bdc4c00e726da3f4b8194a291b58))
* report no lost answer for an item that has already ended ([#41](https://github.com/agent-of-empires/plugin-desks/issues/41)) ([6f2b847](https://github.com/agent-of-empires/plugin-desks/commit/6f2b847b2e98f706fc68cee98bbba40095a13226))
* security and privacy fixes before going public ([#38](https://github.com/agent-of-empires/plugin-desks/issues/38)) ([5e0ab31](https://github.com/agent-of-empires/plugin-desks/commit/5e0ab31abe315e707f153e8878439b843de43ce7))
* separate the starter instructions from what follows in the setup brief ([514525e](https://github.com/agent-of-empires/plugin-desks/commit/514525effa8ff359fe1da67df40f2239d36e3bf3))
* session limits, strict commands and plain words about trust ([#11](https://github.com/agent-of-empires/plugin-desks/issues/11)) ([36b62c9](https://github.com/agent-of-empires/plugin-desks/commit/36b62c940fdd4fcc753685eff6998b026d16f934))
* show a run awaiting approval as its own CI state, not a failure ([9b88d7a](https://github.com/agent-of-empires/plugin-desks/commit/9b88d7ae24f0e03e30dc80e482da192f98324b5f))
* show PRs as they stand and wake the orchestrator less ([#8](https://github.com/agent-of-empires/plugin-desks/issues/8)) ([2567698](https://github.com/agent-of-empires/plugin-desks/commit/2567698d9ea9481b97d60e59e4d28b7dae6f4d40))
* show the stage once in the card header ([f78b070](https://github.com/agent-of-empires/plugin-desks/commit/f78b0703da378a50f1c8ec3bdbb424fda7279c00))
* stop losing answers and keep the worker inside session folders ([#6](https://github.com/agent-of-empires/plugin-desks/issues/6)) ([4d2ae31](https://github.com/agent-of-empires/plugin-desks/commit/4d2ae318de9bfd677beab647d857c93acb270a63))
* stop the plugin from deciding who posts ([#4](https://github.com/agent-of-empires/plugin-desks/issues/4)) ([7b2d7ea](https://github.com/agent-of-empires/plugin-desks/commit/7b2d7ea8e07c846fbe2f3366581a6ed9ff7e31af))
* suggest --delete-worktree only for a worktree aoe made ([81cb71a](https://github.com/agent-of-empires/plugin-desks/commit/81cb71adaab593552499fb0460bf2afb309de819))
* **terminal:** no item keys in rows, and a parked stage under Parked ([#33](https://github.com/agent-of-empires/plugin-desks/issues/33)) ([c792368](https://github.com/agent-of-empires/plugin-desks/commit/c792368fb8af797fe56f7f7121e812c3aa6e91a5))
* type an answer while aoe shows the orchestrator as Running ([#29](https://github.com/agent-of-empires/plugin-desks/issues/29)) ([81f5965](https://github.com/agent-of-empires/plugin-desks/commit/81f5965f6fa926612ab31ba4a366a2970f86f012))

## 0.1.0

- First release: a Build desk page and a Build orchestrator session that take an idea or an
  issue to a merged pull request through sandboxed work sessions, with Start, Plan, Decision,
  Demo, Open PR, Reply and Merge cards; nothing starts and nothing reaches GitHub without a
  click, except a work session's push to its own branch. Built on desk_core, the desk
  framework the review desk shares.
