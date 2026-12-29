<template>
  <div class="home-container">
    <!-- 赛季 / 常规招募提示横幅：展示于首页内容区最上方（常驻显示，不可关闭）；
         外层整条白底与下方 home-hero 的白色背景衔接，避免页面灰底在横幅两侧露出；
         文案/链接由「系统管理-网站配置」banner.* 提供，enabled=false 时整条隐藏。
         FLPR-64：过期内测文案已换成当前赛季 / 常规招募入口。 -->
    <!-- 横幅：当前赛季 / 常规招募入口。wiki 是独立静态站，必须用 <a href>，
         不能走 router-link（SPA 路由无 /wiki/* 会落到软 404）。 -->
    <div v-if="siteConfig.banner.enabled" class="faction-banner-wrap">
      <div class="faction-banner">
        <span class="faction-banner-text">
          {{ siteConfig.banner.text }}
          <a :href="siteConfig.banner.linkUrl" class="faction-banner-link">{{ siteConfig.banner.linkText }}</a>
        </span>
      </div>
    </div>

    <!-- 横幅区域 -->
    <div class="home-hero" id="home-hero" @mousemove="onHeroMove" @mouseleave="onHeroLeave">
      <!-- 星穹粒子画布 / 极光光团 / 漂浮体素 / 指针光斑：均为纯装饰层，不拦截交互 -->
      <HeroCanvas ref="starfield" />
      <div class="hero-aurora" aria-hidden="true">
        <span class="aurora-blob aurora-1"></span>
        <span class="aurora-blob aurora-2"></span>
        <span class="aurora-blob aurora-3"></span>
      </div>
      <div ref="spotlight" class="hero-spotlight" aria-hidden="true"></div>
      <div class="voxel-field" aria-hidden="true">
        <span class="voxel voxel-a"><i></i><i></i><i></i><i></i><i></i><i></i></span>
        <span class="voxel voxel-b"><i></i><i></i><i></i><i></i><i></i><i></i></span>
        <span class="voxel voxel-c"><i></i><i></i><i></i><i></i><i></i><i></i></span>
      </div>
      <div ref="heroContent" class="hero-content">
        <div class="hero-left">
          <div class="hero-badge">
            <span class="hero-live-dot"></span>
            <span class="hero-icon">{{ siteConfig.hero.badgeIcon }}</span>
            <span class="hero-badge-sep"></span>
            <span class="hero-badge-text">{{ siteConfig.hero.badgeText }}</span>
          </div>
          <h1 class="hero-title">
            <template v-for="(part, i) in heroTitleParts" :key="`ht${i}`">
              <span v-if="part.color" :style="{ color: part.color }">{{ part.text }}</span>
              <template v-else>{{ part.text }}</template>
            </template>
          </h1>
          <p class="hero-subtitle">
            <template v-for="(part, i) in heroSubtitleParts" :key="`hs${i}`">
              <span v-if="part.color" :style="{ color: part.color }">{{ part.text }}</span>
              <template v-else>{{ part.text }}</template>
            </template>
          </p>
          <div class="hero-features">
            <span
              v-for="feature in siteConfig.hero.features"
              :key="feature"
              class="feature-tag"
              >{{ feature }}</span
            >
          </div>
          <p class="hero-description">
            <template v-for="(part, i) in heroDescriptionParts" :key="`hd${i}`">
              <span v-if="part.color" :style="{ color: part.color }">{{ part.text }}</span>
              <template v-else>{{ part.text }}</template>
            </template>
          </p>

          <!-- 按钮区域 -->
          <div class="hero-buttons">
            <button
              type="button"
              class="btn btn-primary btn-shine"
              v-magnetic
              @click="scrollToJoin"
            >
              <span class="btn-label"><i class="fa-solid fa-gamepad"></i>加入服务器</span>
            </button>

            <a :href="wikiUrl" target="_blank">
              <button class="btn btn-secondary btn-shine" v-magnetic>
                <span class="btn-label"><i class="fa-solid fa-book-open"></i>查看文档</span>
              </button>
            </a>
          </div>

          <!-- FLPR-64：统计1/2 由监控接口实时提供，3/4 为版本与阵营的可验证事实；
               名称由「系统管理-网站配置」hero.statNLabel 提供，但标签口径固定为活数据 -->
          <div class="hero-stats">
            <div class="stat-item">
              <div class="stat-number" ref="stat1El">{{ heroStat1Number }}</div>
              <div class="stat-label">{{ siteConfig.hero.stat1Label }}</div>
            </div>
            <div class="stat-divider"></div>
            <div class="stat-item">
              <div class="stat-number" ref="stat2El">{{ heroStat2Number }}</div>
              <div class="stat-label">{{ siteConfig.hero.stat2Label }}</div>
            </div>
            <div class="stat-divider"></div>
            <div class="stat-item">
              <div class="stat-number">{{ heroStat3Number }}</div>
              <div class="stat-label">{{ siteConfig.hero.stat3Label }}</div>
            </div>
            <div class="stat-item">
              <div class="stat-number">{{ siteConfig.hero.stat4Number }}</div>
              <div class="stat-label">{{ siteConfig.hero.stat4Label }}</div>
            </div>
          </div>
          <p class="hero-stats-note">在线与延迟来自实时监控接口，未接入时显示「—」，不使用累计自述数字</p>
          <div class="hero-scroll-cue" aria-hidden="true"><span></span></div>
        </div>

        <div class="hero-right">
          <div class="hero-link-container">
            <a @click="openQQGroupLink" class="hero-join-us feature-tag"
              >想要了解更多？欢迎加入我们的QQ群</a
            >
          </div>
          <div class="hero-image-container" @click="openBilibiliVideo">
            <img
              :src="videoCoverImage"
              width="1152"
              height="648"
              fetchpriority="high"
              alt="星穹旅驿服务器宣传视频"
              class="hero-image"
            />
            <div class="hero-image-overlay">
              <div class="hero-image-play">
                <svg
                  style="position: relative; left: 5px"
                  width="60"
                  height="60"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <polygon points="5 3 19 12 5 21 5 3"></polygon>
                </svg>
              </div>
              <div class="hero-video-title">{{ siteConfig.video.title }}</div>
            </div>
          </div>
        </div>
      </div>
    </div>
    <!-- 内容区域 -->
    <div class="home-content">
    <!-- 阵营海报区：名称/口号/号召语/海报图由「系统管理-网站配置」faction.* 提供，
         enabled=false 时整个区块隐藏 -->
    <section v-if="siteConfig.faction.enabled" class="faction-showcase" id="factions">
        <h2 class="home-content-title" data-eyebrow="CHOOSE YOUR SIDE" v-reveal>
          选择 <span style="color: var(--brand)">你的阵营</span>
        </h2>
        <p class="home-content-subtitle" style="margin-bottom: 16px">
          黎明誓约与暮夜同盟争夺星穹界的未来——你的立场，决定这个世界的样子
        </p>
        <!-- FLPR-64：过期内测入口撤下，换成当前赛季的常规招募 / 进服指南 -->
        <a href="/wiki/for-new/quick-start/" class="btn btn-primary faction-beta-btn" v-magnetic>
          <i class="fa-solid fa-shield-halved"></i> 加入当前赛季
        </a>
        <div ref="posterSection" class="faction-cards-wrap">
        <div class="faction-cards">
          <div class="faction-poster faction-poster-dawn tilt-card" v-reveal="80" @mousemove="onCardMove" @mouseleave="onCardLeave">
            <img
              :src="postersActive ? dawnPosterImage : undefined"
              alt="黎明誓约阵营宣传海报"
              class="faction-poster-img"
              loading="lazy"
              decoding="async"
              fetchpriority="low"
            />
            <div class="faction-poster-info">
              <h3 class="faction-poster-name">
                <i class="fa-solid fa-sun"></i> {{ siteConfig.faction.dawnName }}
              </h3>
              <p class="faction-poster-slogan">{{ siteConfig.faction.dawnSlogan }}</p>
              <p class="faction-poster-call">{{ siteConfig.faction.dawnCall }}</p>
            </div>
          </div>
          <div class="faction-poster faction-poster-dusk tilt-card" v-reveal="200" @mousemove="onCardMove" @mouseleave="onCardLeave">
            <img
              :src="postersActive ? duskPosterImage : undefined"
              alt="暮夜同盟阵营宣传海报"
              class="faction-poster-img"
              loading="lazy"
              decoding="async"
              fetchpriority="low"
            />
            <div class="faction-poster-info">
              <h3 class="faction-poster-name">
                <i class="fa-solid fa-moon"></i> {{ siteConfig.faction.duskName }}
              </h3>
              <p class="faction-poster-slogan">{{ siteConfig.faction.duskSlogan }}</p>
              <p class="faction-poster-call">{{ siteConfig.faction.duskCall }}</p>
            </div>
          </div>
        </div>
        <div class="faction-vs" aria-hidden="true"><span>VS</span></div>
        </div>
      </section>

      <section class="why-choose-us" id="features">
        <div class="why-choose-us-content">
          <h2 class="home-content-title" data-eyebrow="BUILT FOR PLAYERS" v-reveal>
            保障 <span style="color: var(--brand)">完善游戏体验</span>
          </h2>
          <p class="home-content-subtitle">
            从稳定的联机环境到昼夜拉锯的阵营战场，我们致力于提供最佳的游戏体验
          </p>
          <div class="why-choose-us-cards">
            <div class="why-card tilt-card" v-reveal="0" @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="why-card-icon blue">
                <svg
                  width="40"
                  height="40"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect>
                  <rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect>
                  <line x1="6" y1="6" x2="6.01" y2="6"></line>
                  <line x1="6" y1="18" x2="6.01" y2="18"></line>
                </svg>
              </div>
              <h3 class="why-card-title">服务高可用</h3>
              <p class="why-card-description">
                选用稳定的云厂商，搭配UptimeKuma监控，保证99%的服务在线率，为玩家提供稳定的联机环境
              </p>
            </div>
            <div class="why-card tilt-card" v-reveal="90" @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="why-card-icon green">
                <svg
                  width="40"
                  height="40"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path>
                </svg>
              </div>
              <h3 class="why-card-title">安全保障</h3>
              <p class="why-card-description">
                使用GrimAC反作弊插件，保障公平的游戏环境。搭配CoreProtect，实现玩家操作的记录，并支持回滚。
              </p>
            </div>
            <div class="why-card tilt-card" v-reveal="180" @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="why-card-icon purple">
                <svg
                  width="40"
                  height="40"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
                  <circle cx="9" cy="7" r="4"></circle>
                  <path d="M23 21v-2a4 4 0 0 0-3-3.87"></path>
                  <path d="M16 3.13a4 4 0 0 1 0 7.75"></path>
                </svg>
              </div>
              <h3 class="why-card-title">活跃社区</h3>
              <p class="why-card-description">
                友好的玩家社区，定期举办活动，丰富的社交体验
              </p>
            </div>
            <div class="why-card tilt-card" v-reveal="270" @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="why-card-icon red">
                <svg
                  width="40"
                  height="40"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M23 4v6h-6"></path>
                  <path d="M1 20v-6h6"></path>
                  <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10"></path>
                  <path d="M20.49 15a9 9 0 0 1-14.85 3.36L1 14"></path>
                </svg>
              </div>
              <h3 class="why-card-title">持续更新</h3>
              <p class="why-card-description">
                定期更新插件和内容，保持游戏新鲜感和可玩性
              </p>
            </div>
          </div>
        </div>
      </section>

      <!-- 加入方式 -->
      <section ref="joinSection" class="join-us" id="join-us">
        <div class="join-us-content">
          <h2 class="home-content-title" data-eyebrow="HOW TO JOIN" v-reveal>
            即刻 <span style="color: var(--brand)">开启冒险旅程</span>
          </h2>
          <p class="home-content-subtitle" id="join">
            只需简单几步，即可开始你的Minecraft冒险之旅
          </p>
          <div class="join-us-steps">
            <div class="join-step tilt-card" v-reveal @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="join-step-number">1</div>
              <div class="join-step-icon">
                <svg
                  t="1769918454256"
                  class="icon"
                  viewBox="0 0 1024 1024"
                  version="1.1"
                  xmlns="http://www.w3.org/2000/svg"
                  p-id="5366"
                  width="32"
                  height="32"
                >
                  <path
                    d="M544.256 605.184l244.224-244.224a31.744 31.744 0 0 1 45.056 45.056l-295.424 295.424a36.864 36.864 0 0 1-51.2 0L190.464 406.528a31.744 31.744 0 1 1 45.056-45.056l244.224 244.224V111.104a32.256 32.256 0 1 1 64 0zM153.6 902.656a32.256 32.256 0 0 1 0-64h716.8a32.256 32.256 0 0 1 0 64z"
                    fill="currentColor"
                    p-id="5367"
                  ></path>
                </svg>
              </div>
              <h3 class="join-step-title">准备客户端</h3>
              <p class="join-step-description">
                Java 版安装
                <a
                  href="https://pcl.ruanmao.net/"
                  target="_blank"
                  class="join-step-link"
                  >PCL2</a
                >
                等启动器；基岩 / 手机安装 Minecraft Bedrock，双端同服互通。<a
                  href="/wiki/for-new/quick-start/"
                  target="_blank"
                  class="join-step-link"
                  >分端教程</a
                >
              </p>
            </div>
            <div class="join-step tilt-card" v-reveal @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="join-step-number">2</div>
              <div class="join-step-icon">
                <svg
                  t="1769918568667"
                  class="icon"
                  viewBox="0 0 1024 1024"
                  version="1.1"
                  xmlns="http://www.w3.org/2000/svg"
                  p-id="6909"
                  id="mx_n_1769918568667"
                  width="32"
                  height="32"
                >
                  <path
                    d="M939.696 268.753c-14.637-13.726-37.719-13.071-51.445 1.602l-485.551 516.969-265.238-261.344c-14.342-14.127-37.392-13.98-51.519 0.364-14.127 14.309-13.945 37.393 0.402 51.483l291.818 287.485c0.109 0.109 0.254 0.144 0.364 0.254s0.144 0.255 0.254 0.364c2.293 2.185 5.062 3.425 7.719 4.88 1.311 0.766 2.438 1.892 3.823 2.438 4.295 1.676 8.846 2.548 13.361 2.548 4.769 0 9.539-0.948 13.98-2.839 1.494-0.619 2.658-1.892 4.043-2.695 2.731-1.603 5.569-2.949 7.901-5.315 0.109-0.109 0.144-0.291 0.255-0.4 0.071-0.11 0.219-0.146 0.326-0.255l511.071-544.096c13.838-14.597 13.074-37.644-1.561-51.441z"
                    p-id="6910"
                    fill="currentColor"
                  ></path>
                </svg>
              </div>
              <h3 class="join-step-title">选择版本</h3>
              <p class="join-step-description">
                Java 版选
                <span class="join-step-highlight">1.21.1~1.21.11</span>
                （推荐 1.21.11）；基岩版用最新正式版，无需 Java 启动器
              </p>
            </div>
            <div class="join-step tilt-card" v-reveal @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="join-step-number">3</div>
              <div class="join-step-icon">
                <svg
                  t="1769918632139"
                  class="icon"
                  viewBox="0 0 1024 1024"
                  version="1.1"
                  xmlns="http://www.w3.org/2000/svg"
                  p-id="7931"
                  width="32"
                  height="32"
                >
                  <path
                    d="M776 187.2c92.8 76.8 152 192 152 321.6 0 230.4-185.6 416-416 416S96 739.2 96 508.8c0-129.6 59.2-244.8 152-321.6 6.4-4.8 12.8-8 20.8-8 17.6 0 32 14.4 32 32 0 11.2-6.4 20.8-14.4 27.2-78.4 64-128 161.6-128 272 0 195.2 156.8 352 352 352s352-156.8 352-352c0-110.4-51.2-209.6-131.2-275.2-6.4-6.4-9.6-14.4-9.6-22.4 0-17.6 14.4-32 32-32 9.6-1.6 17.6 1.6 22.4 6.4z"
                    fill="currentColor"
                    p-id="7932"
                  ></path>
                  <path
                    d="M512 99.2c17.6 0 32 14.4 32 32v448c0 17.6-14.4 32-32 32s-32-14.4-32-32v-448c0-17.6 14.4-32 32-32z"
                    fill="currentColor"
                    p-id="7933"
                  ></path>
                </svg>
              </div>
              <h3 class="join-step-title">进入服务器列表</h3>
              <p class="join-step-description">
                Java 版进入「多人游戏」；基岩版进入「服务器」页点击添加服务器
              </p>
            </div>
            <div class="join-step tilt-card" v-reveal @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="join-step-number">4</div>
              <div class="join-step-icon">
                <svg
                  t="1769918714112"
                  class="icon"
                  viewBox="0 0 1024 1024"
                  version="1.1"
                  xmlns="http://www.w3.org/2000/svg"
                  p-id="9153"
                  width="32"
                  height="32"
                >
                  <path
                    d="M552 471h145v80H552v145h-80V551H327v-80h145V326h80v145z"
                    fill="currentColor"
                    p-id="9154"
                  ></path>
                  <path
                    d="M961 512.5C961 760.2 760.2 961 512.5 961S64 760.2 64 512.5 264.8 64 512.5 64 961 264.8 961 512.5z m-88 0C873 313.401 711.599 152 512.5 152S152 313.401 152 512.5 313.401 873 512.5 873 873 711.599 873 512.5z"
                    fill="currentColor"
                    p-id="9155"
                  ></path>
                </svg>
              </div>
              <h3 class="join-step-title">添加服务器</h3>
              <p class="join-step-description">
                服务器地址填<span class="join-step-highlight">{{ serverDisplay || "加载中…" }}</span
                >；基岩版将主机名与端口分两栏填写（冒号后即端口）
              </p>
            </div>
            <div class="join-step tilt-card" v-reveal @mousemove="onCardMove" @mouseleave="onCardLeave">
              <div class="join-step-number">5</div>
              <div class="join-step-icon">
                <svg
                  t="1769918769666"
                  class="icon"
                  viewBox="0 0 1024 1024"
                  version="1.1"
                  xmlns="http://www.w3.org/2000/svg"
                  p-id="10211"
                  width="32"
                  height="32"
                >
                  <path
                    d="M582.239997 663.142968c-56.713997 0-113.426994-21.589999-156.609992-64.772997-11.728999-11.726999-11.728999-30.792998 0-42.520998 11.728999-11.726999 30.791998-11.726999 42.520998 0 62.910997 62.909997 165.212992 62.909997 228.121989 0L914.94998 337.169984c62.910997-62.909997 62.910997-165.211992 0-228.121989-62.907997-62.909997-165.210992-62.909997-228.119989 0L502.313 293.565986c-11.728999 11.727999-30.792998 11.727999-42.521998 0-11.726999-11.727999-11.726999-30.792998 0-42.520998L644.308994 66.527997c86.364996-86.364996 226.858989-86.364996 313.163985 0 86.304996 86.363996 86.363996 226.857989 0 313.163985L738.794989 598.368971c-43.183998 43.183998-99.898995 64.772997-156.612992 64.772997L582.239997 663.141968zM221.386014 1023.99995c-56.714997 0-113.429994-21.591999-156.611992-64.772997-86.363996-86.364996-86.363996-226.856989 0-313.163985l218.678989-218.678989c86.364996-86.364996 226.858989-86.364996 313.162985 0 11.727999 11.727999 11.727999 30.791998 0 42.520998-11.727999 11.726999-30.792998 11.726999-42.518998 0-62.910997-62.909997-165.213992-62.909997-228.122989 0L107.29402 688.583966c-62.909997 62.907997-62.909997 165.212992 0 228.120989 62.908997 62.907997 165.211992 62.907997 228.121989 0l184.516991-184.517991c11.728999-11.728999 30.793998-11.728999 42.520998 0 11.728999 11.726999 11.728999 30.790998 0 42.520998L377.938007 959.226953C334.755009 1002.407951 278.040011 1023.99995 221.325014 1023.99995L221.386014 1023.99995z"
                    fill="currentColor"
                    p-id="10212"
                  ></path>
                </svg>
              </div>
              <h3 class="join-step-title">连接服务器</h3>
              <p class="join-step-description">
                连接成功后，在登录服选择你的阵营——黎明誓约或暮夜同盟，冒险即刻开始
              </p>
            </div>
          </div>
        </div>
      </section>

      <!-- FLPR-63：/wiki/ 落地页集群的静态入口。全部使用真实 <a href>，
           无 JS 也能从首页顺着链接遍历到各指南页（VitePress 已输出静态 HTML）。 -->
      <section class="wiki-landing" id="wiki-guides">
        <h2 class="home-content-title" data-eyebrow="PLAYER GUIDES" v-reveal>
          完整 <span style="color: var(--brand)">玩家指南</span>
        </h2>
        <p class="home-content-subtitle">
          进服教程、阵营规则、版本支持与架构说明均有纯文字版，无需运行 JavaScript 即可阅读。
        </p>
        <div class="wiki-landing-links" v-reveal>
          <a href="/wiki/for-new/quick-start/">进服指南（Java / 基岩并列）</a>
          <a href="/wiki/for-new/versions/">版本与客户端支持范围（1.21.1 ~ 1.21.11）</a>
          <a href="/wiki/for-new/factions/">黎明誓约 / 暮夜同盟阵营规则</a>
          <a href="/wiki/develop/architecture/">插件清单与技术架构</a>
          <a href="/wiki/about/service-status/">服务状态说明</a>
          <a href="/wiki/about/announcements/">活动与公告归档</a>
        </div>
      </section>

      <!-- 玩家社区 -->
      <section ref="forumSection" class="player-forum" id="forum">
        <h2 class="home-content-title" data-eyebrow="COMMUNITY" v-reveal>
          社区中心 <span style="color: var(--brand)">热门帖子</span>
        </h2>
        <p class="home-content-subtitle" style="margin-bottom: 30px;">
          看看玩家们正在热议的内容，加入社区分享你的游戏经验
        </p>

        <div v-if="!homeForumPosts" class="home-forum-grid" role="status" aria-label="热门帖子加载中">
          <div v-for="n in cardLimit" :key="n" class="feed-placeholder" aria-hidden="true"></div>
        </div>
        <div v-else-if="homeForumPosts.length" class="home-forum-grid">
          <component
            :is="postCard"
            v-for="(post, pi) in homeForumPosts"
            :key="post.id"
            :post="post"
            class="home-forum-post tilt-card"
            :tabindex="0"
            role="link"
            :aria-label="`查看帖子：${post.title}`"
            v-reveal="pi * 90"
            @click="goForumPost"
            @keyup.enter="goForumPost(post)"
            @mousemove="onCardMove"
            @mouseleave="onCardLeave"
          />
        </div>
        <div v-else class="home-forum-status">
          <i class="fa-regular fa-comments"></i>
          <span>社区正在等待第一篇热门帖子，欢迎来分享你的故事。</span>
        </div>

        <router-link to="/forum" class="forum-link" v-magnetic>
          进入社区讨论 <i class="fa-solid fa-arrow-right"></i>
        </router-link>
      </section>

      <!-- 资源区从预渲染起就占位；请求完成后，只展示已发布资源。 -->
      <section v-if="!homeResources || homeResources.length" ref="resourcesSection" class="home-resources" id="resources">
        <h2 class="home-content-title" data-eyebrow="RESOURCES" v-reveal>
          最新 <span style="color: var(--brand)">资源</span>
        </h2>
        <p class="home-content-subtitle" style="margin-bottom: 24px">
          本组织自研的模组、插件等资源，文件由 GitHub 托管
        </p>
        <div v-if="!homeResources" class="home-res-grid" role="status" aria-label="最新资源加载中">
          <div v-for="n in cardLimit" :key="n" class="feed-placeholder" aria-hidden="true">
            <div class="home-res-cover"></div>
          </div>
        </div>
        <div v-else class="home-res-grid">
          <router-link
            v-for="(r, ri) in homeResources"
            :key="r.id"
            :to="`/resources/${r.slug}`"
            class="home-res-card tilt-card"
            v-reveal="ri * 90"
            @mousemove="onCardMove"
            @mouseleave="onCardLeave"
          >
            <div class="home-res-cover">
              <img v-if="r.coverUrl" :src="r.coverUrl" :alt="r.name" loading="lazy" />
              <div v-else class="home-res-cover-ph"><i class="fa-solid fa-cube"></i></div>
              <span v-if="r.featured" class="home-res-badge">推荐</span>
            </div>
            <div class="home-res-body">
              <div class="home-res-name">
                <img v-if="r.iconUrl" :src="r.iconUrl" :alt="r.name" loading="lazy" />
                <i v-else class="fa-solid fa-cube"></i>
                <span>{{ r.name }}</span>
              </div>
              <p class="home-res-summary">{{ r.summary || "暂无简介" }}</p>
              <div class="home-res-meta">
                <span><i class="fa-solid fa-download"></i> {{ formatCount(r.downloadCount) }}</span>
                <span>{{ formatRelativeTime(r.updateTime) }}</span>
              </div>
            </div>
          </router-link>
        </div>
        <div class="home-res-more">
          <router-link to="/resources" class="forum-link">进入资源中心 <i class="fa-solid fa-arrow-right"></i></router-link>
        </div>
      </section>

      <!-- 服务器地址卡片 -->
      <section ref="statusSection" class="server-address" id="status">
        <h2 class="home-content-title" data-eyebrow="LIVE STATUS" v-reveal>
          实时 <span style="color: var(--brand)">查看服务状态</span>
        </h2>
        <p class="home-content-subtitle" style="margin-bottom: 20px">
          服务器当前状态，实时更新
        </p>
        <div v-if="serverConfigLoading || motdUrl" class="server-address-card">
          <iframe
            v-if="statusActive && motdUrl"
            id="mc-status-iframe"
            title="服务器实时状态"
            frameborder="0"
            scrolling="no"
            :src="motdUrl"
          ></iframe>
        </div>
      </section>
    </div>

  </div>
</template>

<script>
import { markRaw } from "vue";
import HeroCanvas from "../components/HeroCanvas.vue";
import { animateNumber } from "../utils/scrollReveal.js";
import { themeState } from "../utils/theme.js";

// 必须 import 引入，Vite 才会打包该图片；直接写 /src/ 绝对路径 build 后会 404
import videoBg from "../assets/images/video-bg.webp";
import factionDawnImg from "../assets/images/faction-dawn.webp";
import factionDuskImg from "../assets/images/faction-dusk.webp";

import McConfig from "../config/mc-config.js";
import { serverConfigAPI, serverMonitorAPI, siteConfigAPI, resourcesAPI, forumAPI } from "../api/api.js";
import { parseHighlight } from "../utils/highlight.js";
import { formatCount, formatRelativeTime } from "../utils/forumFormat.js";

// 首页个性化默认值：与后端 site_config.DEFAULTS 同一口径的兜底副本——
// 接口失败/未部署时不开天窗（页面行为与配置功能上线前一致）。
const HOME_DEFAULT_CONFIG = {
  banner: {
    enabled: false,
    text: "🔔 S1「长夜与残阳」赛季进行中 · 黎明誓约 / 暮夜同盟 常规招募开放",
    linkText: "查看进服指南",
    linkUrl: "/wiki/for-new/quick-start/",
  },
  hero: {
    badgeIcon: "1.21.11",
    badgeText: "Java / 基岩双端互通",
    title: "欢迎来到 [[星穹旅驿]]",
    subtitle: "在这里，体验[[阵营对抗]]乱世生存",
    features: ["阵营对抗", "多端互通", "友好社区", "超多插件玩法"],
    description:
      "星穹旅驿是一个以阵营对抗为核心的《我的世界》乱世生存服务器。大崩裂之后，星穹界长夜与残阳交替：[[黎明誓约]]立志重建秩序、点燃曙光灯塔，{{暮夜同盟}}则拥抱长夜、信奉强者为尊。选择你的立场，在这场不会终结的拉锯战中，把世界改成你想要的样子。基于 Geyser + Velocity + Paper 1.21.11 核心技术，实现 Java/基岩多端互通。",
    // FLPR-64：首屏不再使用 83,051 / 24/7 / 30+ / 6 这类累计或静态自述。
    // 四个槽位改为可验证数据：前两项来自实时接口，后两项来自版本与阵营配置。
    stat1Label: "实时在线人数",
    stat2Label: "服务器延迟",
    stat3Number: "1.21.11",
    stat3Label: "当前推荐版本",
    stat4Number: "2",
    stat4Label: "对抗阵营",
  },
  video: {
    title: "星穹旅驿服务器宣传视频",
    url: "https://www.bilibili.com/video/BV1aN6CBgEL3",
    cover: "",
  },
  faction: {
    enabled: true,
    dawnName: "黎明誓约",
    dawnSlogan: "以光为界，守土求生；火种不熄，黎明必至。",
    dawnCall: "加入黎明誓约——你愿意成为火种吗？",
    dawnImage: "",
    duskName: "暮夜同盟",
    duskSlogan: "长夜将至，强者为尊；既然乱世，就燃得更旺。",
    duskCall: "加入暮夜同盟——你愿意在长夜中狩猎吗？",
    duskImage: "",
  },
  forum: { carouselImages: "" },
  footer: {
    enabled: true,
    sponsorTitle: "本项目由快跑云集团扶持",
    sponsorLogo: "",
    sponsorDesc: ["快跑云集团 · 基础AIDC服务商", "定义下一代AIDC算力基线"],
    sponsorLink: "https://www.fastrun.com.cn/",
    columns: [
      { title: "服务器信息", text: "首页", url: "/" },
      { title: "服务器信息", text: "服务器公告", url: "/announcements" },
      { title: "社区", text: "进入社区", url: "/forum" },
      { title: "社区", text: "发布文章", url: "/forum/new" },
      { title: "活动信息", text: "当前赛季", url: "/wiki/for-new/quick-start/" },
      { title: "联系我们", text: "联系服主", url: "mailto:3896301937@qq.com" },
      { title: "联系我们", text: "加入我们", url: "https://jq.qq.com/?_wv=1027194278" },
    ],
    copyright: [
      "2025-2026 星穹旅驿 Minecraft 服务器",
      "| 本服务器与Mojang及Microsoft无关",
      "联系我们: 3896301937@qq.com",
      "加入QQ群: 942235691",
    ],
  },
};

export default {
  name: "Home",
  components: { HeroCanvas },
  data() {
    return {
      // 站点配置（系统管理-网站配置）：挂载后异步拉取覆盖；先落默认值保证首屏不空
      siteConfig: JSON.parse(JSON.stringify(HOME_DEFAULT_CONFIG)),
      postersActive: false,
      statusActive: false,
      serverConfigLoading: true,
      // 两个列表均以 null 表示尚未返回，空数组表示已完成但没有可展示的内容。
      cardLimit: 3,
      homeResources: null,
      homeForumPosts: null,
      postCard: null,
      // FLPR-64：首屏活数据。null 表示接口未返回/离线，模板显示「—」而不是编造数字。
      liveStats: {
        online: null,
        ping: null,
        maxPlayers: null,
        version: "",
        status: ""
      },
      // 游戏服务器地址由后端 /monitor/servers 提供，挂载后异步获取
      serverAddress: "",
      serverPort: null,
      supportedVersions: McConfig.server.supportedVersions,
      qqGroup: McConfig.qqGroup,
      // 文档入口（VitePress wiki），来自 VITE_WIKI_URL，经 mc-config.js 读取
      wikiUrl: McConfig.wikiUrl,
      // 宣传视频封面（import 引入保证打包）
      videoBg,
      // 阵营宣传海报（import 引入保证打包）
      factionDawnImg,
      factionDuskImg,
    };
  },
  computed: {
    /**
     * hero 主标题/副标题/介绍：解析 [[绿]] {{紫}} 高亮标记为 {text, color} 段数组，
     * 模板 v-for 渲染 span（不走 v-html，无注入风险）
     */
    heroTitleParts() {
      return parseHighlight(this.siteConfig.hero.title);
    },
    heroSubtitleParts() {
      return parseHighlight(this.siteConfig.hero.subtitle);
    },
    heroDescriptionParts() {
      return parseHighlight(this.siteConfig.hero.description);
    },
    /** 优先展示后台配置的阵营海报。 */
    dawnPosterImage() {
      return this.siteConfig.faction.dawnImage || this.factionDawnImg;
    },
    duskPosterImage() {
      return this.siteConfig.faction.duskImage || this.factionDuskImg;
    },
    /**
     * 宣传视频封面：同上，空则回退打包内默认封面
     */
    videoCoverImage() {
      return this.siteConfig.video.cover || this.videoBg;
    },
    /** 地址和端口来自监控配置。 */
    serverDisplay() {
      return this.serverAddress ? `${this.serverAddress}:${this.serverPort}` : "";
    },
    /**
     * FLPR-64：首屏数字 = 可验证活数据。
     * 统计1：监控接口在线人数；统计2：接口延迟。接口未就绪/离线时显示「—」，
     * 不再用 114514 / 24/7 / 30+ / 6 这类累计或静态自述充当首屏主数字。
     */
    heroStat1Number() {
      const n = this.liveStats.online;
      return n === null || n === undefined ? "—" : String(n);
    },
    heroStat2Number() {
      const n = this.liveStats.ping;
      return n === null || n === undefined ? "—" : `${n} ms`;
    },
    heroStat3Number() {
      // 服务端 SLP 返回的核心版本号（如 Purpur 1.21.11）优先，失败回退配置推荐版本
      const match = (this.liveStats.version || "").match(/1\.\d+(?:\.\d+)?/);
      return match ? match[0] : this.siteConfig.hero.stat3Number;
    },
    /**
     * 第三方 MOTD 状态卡片地址（地址加载完成前不渲染 iframe）
     */
    motdUrl() {
      if (!this.serverAddress) return "";
      const query = new URLSearchParams({
        ip: this.serverAddress, port: this.serverPort, stype: "auto", dark: themeState.resolved === "dark",
      });
      return `https://motd.minebbs.com/iframe?${query}`;
    },
  },
  watch: {
    // 监控数据一次更新两个数字，等 DOM 更新后只启动一轮动画。
    liveStats: { handler: "animateStats", flush: "post" },
  },
  mounted() {
    this._pointerMotion = window.matchMedia(
      "(min-width: 769px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)"
    );
    this.fetchSiteConfig();
    this.fetchLiveStats();
    this.fetchServerConfig();

    // 浏览器原生 lazy 可能提前数屏下载；按目标区块的实际位置分别触发一次。
    this._lazyObservers = [];
    const whenNear = (element, margin, load) => {
      if (!element || !("IntersectionObserver" in window)) {
        load();
        return;
      }
      const observer = new IntersectionObserver((entries) => {
        if (!entries.some(entry => entry.isIntersecting)) return;
        observer.disconnect();
        load();
      }, { rootMargin: `${margin}px 0px` });
      observer.observe(element);
      this._lazyObservers.push(observer);
    };
    whenNear(this.$refs.posterSection, 280, () => { this.postersActive = true; });
    // 窄屏两组卡片可能相隔数屏，直接跳到资源区时不一定经过社区。
    whenNear(this.$refs.forumSection, 900, this.fetchHomeForumPosts);
    whenNear(this.$refs.resourcesSection, 900, this.fetchHomeResources);
    whenNear(this.$refs.statusSection, 320, () => { this.statusActive = true; });
  },
  beforeUnmount() {
    this._lazyObservers.forEach(observer => observer.disconnect());
    if (this._heroFrame) cancelAnimationFrame(this._heroFrame);
    if (this._cancelStat1) this._cancelStat1();
    if (this._cancelStat2) this._cancelStat2();
  },
  methods: {
    // 模板用到这两个从 forumFormat.js 导入的辅助函数；Options API 不会自动暴露
    // 顶层 import 给模板，必须显式挂到 methods（与 PostCard.vue 一致）。
    // 否则首页「最新资源」卡片渲染时抛 `formatCount is not a function`，
    // 损坏的 vnode 树在卸载时报错并中断路由切换（首页点「资源中心」卡在首页）。
    formatCount,
    formatRelativeTime,
    /**
     * FLPR-64：首屏活数据统一取监控接口（与 OnlineCounter 同一数据源）。
     * 接口尚未接入真实玩家数时 onlinePlayers 可能为 0：只有 status=online 才采信，
     * 否则保持 null 由模板显示「—」，避免把占位值当真实数据展示。
     */
    async fetchLiveStats() {
      try {
        const result = await serverMonitorAPI.getServerInfo(McConfig.server.id);
        const status = result.status || "";
        this.liveStats = {
          online: status === "online" && result.onlinePlayers > 0 ? result.onlinePlayers : null,
          ping: status === "online" && result.ping > 0 ? result.ping : null,
          // 0 ms 属于监控占位值，不当作真实延迟展示
          maxPlayers: result.maxPlayers || null,
          version: (result.info && result.info.version) || "",
          status
        };
      } catch (err) {
        console.error("获取实时监控数据失败:", err);
      }
    },
    /**
     * 从后端获取游戏服务器地址（单一数据源），取主服务器
     */
    async fetchServerConfig() {
      try {
        const result = await serverConfigAPI.getServers();
        const servers = result.servers || [];
        const primary =
          servers.find((s) => s.id === result.primary) || servers[0];
        if (primary) {
          this.serverAddress = primary.address;
          this.serverPort = primary.port;
        }
      } catch (err) {
        console.error("获取服务器配置失败:", err);
      } finally {
        this.serverConfigLoading = false;
      }
    },
    /**
     * 从后端获取站点配置（系统管理-网站配置）；失败保持默认值不开天窗
     */
    async fetchSiteConfig() {
      try {
        const data = await siteConfigAPI.getConfig();
        this.applySiteConfig(data);
      } catch (err) {
        console.error("获取站点配置失败:", err);
      }
    },
    async showCards(apply) {
      const status = this.$refs.statusSection;
      if (!status) return;
      // 平滑滚动仍会去旧坐标。等滚动停下再替换骨架，连续手动滚动最多等半秒。
      const deadline = performance.now() + 500;
      let y;
      do {
        y = window.scrollY;
        await new Promise(requestAnimationFrame);
      } while (status.isConnected && window.scrollY !== y && performance.now() < deadline);
      if (!status.isConnected) return;

      // 列表不足三张或整个区块消失时，原生滚动锚点可能也被移除。
      // 仅用户已停在状态区或更下方时，补偿浏览器未自动抵消的位移。
      const top = status.getBoundingClientRect().top;
      apply();
      if (y !== window.scrollY || top > window.innerHeight / 2) return;
      await this.$nextTick();
      if (!status.isConnected) return;
      const shift = status.getBoundingClientRect().top - top;
      if (Math.abs(shift) > 1) window.scrollBy({ top: shift, behavior: "instant" });
    },
    /**
     * 首页「最新 / 精选资源」卡片（资源中心 P1）：复用公开列表接口
     * GET /api/resources?sort=updated_desc，取前 6 个再按「精选优先、最新补位」
     * 排出前 3 张卡片；失败静默（区块不渲染），不打扰首屏。
     */
    async fetchHomeResources() {
      let cards = [];
      try {
        const data = await resourcesAPI.getResources({
          sort: "updated_desc",
          page: 1,
          pageSize: 6,
        });
        const items = data.items || [];
        const featured = items.filter((r) => r.featured);
        const rest = items.filter((r) => !r.featured);
        cards = [...featured, ...rest].slice(0, this.cardLimit);
      } catch (err) {
        console.error("获取首页资源卡片失败:", err);
      }
      await this.showCards(() => { this.homeResources = cards; });
    },
    /**
     * 首页社区中心：按浏览量获取已发布帖子，固定展示前三篇热门内容。
     * 失败时保留空态，不阻断首页其他模块。
     */
    async fetchHomeForumPosts() {
      let posts = [];
      let card = null;
      try {
        // 卡片、徽章及样式不进首页入口；与数据并行加载，就绪后再一起替换骨架。
        const [data, module] = await Promise.all([
          forumAPI.getArticles({ page: 1, pageSize: this.cardLimit, sort: "views" }),
          import("../components/forum/PostCard.vue"),
        ]);
        card = markRaw(module.default);
        posts = (data.items || []).slice(0, this.cardLimit);
      } catch (err) {
        console.error("获取首页热门帖子失败:", err);
      }
      await this.showCards(() => {
        this.postCard = card;
        this.homeForumPosts = posts;
      });
    },
    /**
     * 应用站点配置：按区合并到默认值（后端新增字段缺失时仍有兜底）。
     * FLPR-64：首屏四个统计槽位固定为可验证数据口径，后台若仍是旧的
     * 「注册玩家 / 24/7 / 30+ / 6」配置，也强制覆盖为活数据标签，防止过期自述回潮。
     */
    applySiteConfig(data) {
      // 与 App 共用响应，首页只在自己的副本上转换字段。
      const cfg = JSON.parse(JSON.stringify({ ...HOME_DEFAULT_CONFIG, ...data }));
      // hero.features 后端存的是每行一个的字符串，这里转数组
      if (typeof cfg.hero.features === "string") {
        cfg.hero.features = cfg.hero.features
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean);
      }
      // footer：后端存行式文本，这里解析成结构化数组
      // columns 每行「栏目名|链接文字|链接地址」；sponsorDesc/copyright 每行一条
      if (typeof cfg.footer.columns === "string") {
        cfg.footer.columns = cfg.footer.columns
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean)
          .map((line) => {
            const [title = "", text = "", url = ""] = line.split("|").map((p) => p.trim());
            return { title, text, url };
          })
          .filter((c) => c.title && c.url);
      }
      for (const key of ["sponsorDesc", "copyright"]) {
        if (typeof cfg.footer[key] === "string") {
          cfg.footer[key] = cfg.footer[key]
            .split("\n")
            .map((s) => s.trim())
            .filter(Boolean);
        }
      }
      // FLPR-64：固定统计口径（实时在线 / 延迟 / 推荐版本 / 阵营数），值由 computed 与配置共同提供
      const hero = cfg.hero || {};
      Object.assign(hero, {
        stat1Label: "实时在线人数",
        stat2Label: "服务器延迟",
        stat3Number: "1.21.11",
        stat3Label: "当前推荐版本",
        stat4Number: "2",
        stat4Label: "对抗阵营"
      });
      // 首页首屏横幅已移除：导航与深空主视觉直接衔接，避免多一条蓝色色带割裂画面
      if (cfg.banner) cfg.banner.enabled = false;
      cfg.hero = hero;
      this.siteConfig = cfg;
      // 页脚配置同步到全局（footer 在 App.vue 渲染，经 provide/inject 传递）
      this.$root.$footerConfig = cfg.footer;
      window.dispatchEvent(new CustomEvent("site-footer-config", { detail: cfg.footer }));
    },
    /**
     * 首屏统计数字滚动：仅对真实数字做 count-up，「—」直接显示。
     */
    animateStats() {
      if (this._cancelStat1) this._cancelStat1();
      if (this._cancelStat2) this._cancelStat2();
      const el1 = this.$refs.stat1El;
      const el2 = this.$refs.stat2El;
      if (el1) this._cancelStat1 = animateNumber(el1, this.heroStat1Number, 1400);
      if (el2) this._cancelStat2 = animateNumber(el2, this.liveStats.ping, 1400, ' ms');
    },
    /**
     * 卡片交互：鼠标跟随的光斑 + 轻微 3D 倾斜；纯 CSS 变量驱动，不动 DOM 结构。
     * 移动端 / 减少动效偏好下跳过布局读取。
     */
    onCardMove(e) {
      if (!this._pointerMotion.matches) return;
      const el = e.currentTarget;
      const rect = el.getBoundingClientRect();
      const px = (e.clientX - rect.left) / Math.max(rect.width, 1);
      const py = (e.clientY - rect.top) / Math.max(rect.height, 1);
      el.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`);
      el.style.setProperty('--my', `${(py * 100).toFixed(1)}%`);
      el.style.setProperty('--rx', `${((0.5 - py) * 7).toFixed(2)}deg`);
      el.style.setProperty('--ry', `${((px - 0.5) * 7).toFixed(2)}deg`);
    },
    onCardLeave(e) {
      const el = e.currentTarget;
      el.style.setProperty('--rx', '0deg');
      el.style.setProperty('--ry', '0deg');
    },
    // 三个图层共用一次布局读取，只平移光斑和前景，不重绘整块渐变。
    onHeroMove({ currentTarget, clientX, clientY }) {
      if (!this._pointerMotion.matches || this._heroFrame) return;
      this._heroFrame = requestAnimationFrame(() => {
        this._heroFrame = 0;
        const rect = currentTarget.getBoundingClientRect();
        const x = clientX - rect.left;
        const y = clientY - rect.top;
        const px = x / rect.width - 0.5;
        const py = y / rect.height - 0.5;
        this.$refs.starfield.movePointer(x, y, px, py);
        this.$refs.spotlight.style.transform = `translate3d(${x}px, ${y}px, 0)`;
        this.$refs.heroContent.style.transform = `translate3d(${-10 * px}px, ${-8 * py}px, 0)`;
      });
    },
    onHeroLeave() {
      cancelAnimationFrame(this._heroFrame);
      this._heroFrame = 0;
      this.$refs.starfield.clearPointer();
      this.$refs.spotlight.style.transform = '';
      this.$refs.heroContent.style.transform = '';
    },
    scrollToJoin() {
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      // 上层有 overflow:hidden，部分浏览器的 scrollIntoView 会忽略滚动边距。
      const navHeight = document.querySelector('#app > nav')?.offsetHeight || 0;
      const top = window.scrollY + this.$refs.joinSection.getBoundingClientRect().top - navHeight;
      window.scrollTo({ top, behavior: reduced ? "instant" : "smooth" });
    },
    goForumPost(post) {
      if (post?.id) this.$router.push(`/forum/post/${post.id}`);
    },
    openQQGroupLink() {
      window.open(this.qqGroup.inviteLinkUrl, "_blank");
    },
    openBilibiliVideo() {
      window.open(this.siteConfig.video.url, "_blank");
    },
  },
};
</script>

<style scoped>
/* 预渲染内容从第一帧就可读，不在客户端挂载时隐藏后重新入场。 */
@media (prefers-reduced-motion: no-preference) {
  .hero-left, .hero-right { animation: hero-enter 0.35s ease-out; }
  @keyframes hero-enter {
    from { opacity: 0.8; transform: translateY(8px); }
  }
}

.home-container {
  max-width: 100%;
  margin: 0 auto;
  padding: 0px;
}

/* 为什么选择我们的服务器 */
.why-choose-us {
  padding: 80px 0;
  margin: 40px 0;
  border-radius: 12px;
  overflow: hidden;
}

.why-choose-us-content {
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 20px;
  text-align: center;
}

/* ── 阵营对抗展示 ── */
.faction-showcase {
  padding: 80px 0 40px;
}

.faction-beta-btn {
  display: inline-block;
  margin-bottom: 30px;
  text-decoration: none;
}

.faction-cards {
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 20px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 32px;
}

.faction-poster {
  background-color: var(--surface);
  border: 3px solid var(--border-color);
  box-shadow: 4px 4px 0 0 var(--border-color);
  overflow: hidden;
  transition: transform 0.2s ease, box-shadow 0.2s ease;
}

.faction-poster:hover {
  transform: translate(-2px, -2px);
  box-shadow: 6px 6px 0 0 var(--border-color);
}

.faction-poster-img {
  display: block;
  width: 100%;
  aspect-ratio: 3 / 2;
  object-fit: cover;
  border-bottom: 3px solid var(--border-color);
}

.faction-poster-info {
  padding: 16px 18px 20px;
  text-align: center;
}

.faction-poster-name {
  font-size: 20px;
  font-weight: bold;
  margin: 0 0 8px;
}

.faction-poster-name i {
  margin-right: 4px;
}

.faction-poster-dawn .faction-poster-name {
  color: var(--primary-color);
}

.faction-poster-dusk .faction-poster-name {
  color: #7c3aed;
}

.faction-poster-slogan {
  font-size: 13px;
  color: var(--text-2);
  margin: 0 0 6px;
  line-height: 1.7;
}

.faction-poster-call {
  font-size: 13px;
  font-weight: bold;
  margin: 0;
}

.faction-poster-dawn .faction-poster-call {
  color: var(--primary-color);
}

.faction-poster-dusk .faction-poster-call {
  color: #7c3aed;
}

@media (max-width: 768px) {
  .faction-cards {
    grid-template-columns: 1fr;
    gap: 24px;
  }
}

.server-address {
  padding: 80px 0;
  margin: 40px 0;
  border-radius: 12px;
  overflow: hidden;
}

.home-content-title {
  font-size: 40px;
  font-weight: bold;
  color: var(--text);
  margin-bottom: 16px;
}

.home-content-subtitle {
  font-size: 20px;
  color: var(--text-2);
  margin-bottom: 60px;
}

.why-choose-us-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
  gap: 30px;
  margin-top: 40px;
}

.why-card {
  background-color: var(--surface);
  padding: 40px 30px;
  border-radius: 12px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
  transition: all 0.3s ease;
  text-align: center;
}

.why-card:hover {
  transform: translateY(-8px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.why-card-icon {
  width: 80px;
  height: 80px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0 auto 24px;
  font-size: 24px;
  color: white;
}

.why-card-icon.blue {
  background-color: color-mix(in srgb, var(--info) 10%, transparent);
  color: var(--info);
}

.why-card-icon.green {
  background-color: color-mix(in srgb, var(--success) 10%, transparent);
  color: var(--success);
}

.why-card-icon.purple {
  background-color: rgba(139, 92, 246, 0.1);
  color: #8b5cf6;
}

.why-card-icon.red {
  background-color: color-mix(in srgb, var(--danger) 10%, transparent);
  color: var(--danger);
}

.why-card-title {
  font-size: 18px;
  font-weight: 600;
  color: var(--text);
  margin-bottom: 16px;
}

.why-card-description {
  font-size: 14px;
  color: var(--text-2);
  line-height: 1.6;
}

/* 加入方式 */
.join-us {
  padding: 80px 0;
  margin: 40px 0;
  border-radius: 12px;
  overflow: hidden;
}

.join-us-content {
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 20px;
  text-align: center;
}

.join-us-steps {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 30px;
  margin-bottom: 60px;
}

.join-step {
  background-color: var(--surface);
  padding: 30px 20px;
  border-radius: 12px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
  transition: all 0.3s ease;
  text-align: center;
  position: relative;
}

.join-step:hover {
  transform: translateY(-8px);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.join-step-number {
  position: absolute;
  top: -15px;
  left: 50%;
  transform: translateX(-50%);
  width: 30px;
  height: 30px;
  background-color: var(--brand);
  color: var(--text-on-brand);
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: bold;
  font-size: 14px;
  box-shadow: 0 2px 8px color-mix(in srgb, var(--brand) 30%, transparent);
}

.join-step-icon {
  width: 60px;
  height: 60px;
  border-radius: 50%;
  background-color: color-mix(in srgb, var(--brand) 10%, transparent);
  color: var(--brand);
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0 auto 20px;
}

.join-step-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--text);
  margin-bottom: 12px;
}

.join-step-description {
  font-size: 14px;
  color: var(--text-2);
  line-height: 1.6;
}

.join-step-link {
  color: var(--brand);
  text-decoration: none;
  font-weight: 500;
  transition: color 0.3s ease;
}

.join-step-link:hover {
  color: var(--brand-hover);
  text-decoration: underline;
}

.join-step-highlight {
  color: var(--brand);
  font-weight: 600;
}

/* 服务器地址卡片 */
.server-address-card {
  width: min(700px, 100%);
  height: 450px;
  margin: 0 auto;
  overflow: hidden;
  border-radius: 12px;
}
.server-address-card iframe {
  display: block;
  width: 100%;
  height: 100%;
}

.server-address-icon {
  width: 60px;
  height: 60px;
  background-color: rgba(255, 255, 255, 0.2);
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.server-address-info {
  flex: 1;
  text-align: left;
}

.server-address-label {
  font-size: 14px;
  font-weight: 500;
  opacity: 0.9;
  margin-bottom: 8px;
}

.server-address-value {
  display: flex;
  align-items: center;
  gap: 12px;
}

.server-address-text {
  font-size: 20px;
  font-weight: bold;
  font-family: "Courier New", monospace;
}

/* ── FLPR-63：/wiki/ 落地页入口（真实 a 链接，跟随主题令牌与窄屏布局） ── */
.wiki-landing {
  padding: 40px 20px;
  margin: 40px 20px;
  border-radius: 12px;
  background-color: var(--surface);
}
.wiki-landing-links {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 16px;
  justify-content: center;
  max-width: 1200px;
  margin: 0 auto;
}
.wiki-landing-links a {
  display: inline-block;
  padding: 10px 16px;
  border: 1px solid var(--border-soft);
  border-radius: 8px;
  color: var(--brand);
  text-decoration: none;
  font-size: 14px;
  transition: border-color 0.2s ease, background-color 0.2s ease;
}
.wiki-landing-links a:hover {
  border-color: var(--brand);
  background-color: color-mix(in srgb, var(--brand) 8%, transparent);
}
@media (max-width: 768px) {
  .wiki-landing {
    padding: 30px 10px;
    margin: 30px 10px;
  }
  .wiki-landing-links {
    flex-direction: column;
    align-items: stretch;
  }
}

/* 预渲染与加载时沿用真实网格的列数、间距和封面比例，避免直跳状态区时整屏移位。
   只估算骨架的文字高度，不限制实际卡片换行。 */
.feed-placeholder {
  overflow: hidden;
  border: 1px solid var(--border-soft);
  border-radius: 16px;
  background: var(--surface);
}
.feed-placeholder::after {
  content: "";
  display: block;
  height: 128px;
  margin: 0 16px;
  background:
    linear-gradient(var(--border-soft) 0 0) left 18px / 58% 16px,
    linear-gradient(var(--surface-3) 0 0) left 50px / 100% 12px,
    linear-gradient(var(--surface-3) 0 0) left 72px / 80% 12px;
  background-repeat: no-repeat;
}
.home-forum-grid .feed-placeholder { min-height: 256px; }

/* 首页社区中心：三个热门帖子 */
.home-forum-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  max-width: 1120px;
  margin: 0 auto 28px;
  text-align: left;
}
.home-forum-post {
  min-width: 0;
  text-align: left;
  height: 100%;
}
.home-forum-post :deep(.post-foot) {
  align-items: stretch;
}
@media (max-width: 900px) and (min-width: 769px) {
  .home-forum-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.home-forum-status {
  min-height: 132px;
  max-width: 1120px;
  margin: 0 auto 28px;
  padding: 28px 20px;
  border: 1px dashed var(--border-soft);
  border-radius: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--text-2);
  background: color-mix(in srgb, var(--surface) 82%, transparent);
}
.home-forum-status i {
  color: var(--brand);
}
/* 玩家论坛样式 */
.player-forum {
  padding: 0 20px;
  margin: 0 20px;
  border-radius: 12px;
  overflow: hidden;
  text-align: center;
}

/* ── 首页「最新资源」卡片（资源中心 P1）：与详情页卡片同视觉语言 ── */
.home-resources {
  padding: 0 20px;
  margin: 40px 20px 0;
  text-align: center;
}
.home-res-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}
.home-res-card {
  display: flex;
  flex-direction: column;
  background: var(--fx-card, var(--surface));
  border: 1px solid var(--fx-line, var(--border-soft));
  border-radius: 12px;
  overflow: hidden;
  text-decoration: none;
  color: inherit;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
  transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease;
}
.home-res-card:hover {
  transform: translateY(-3px);
  border-color: var(--brand-tint-2);
  box-shadow: 0 6px 18px color-mix(in srgb, var(--brand) 15%, transparent);
}
.home-res-cover {
  position: relative;
  aspect-ratio: 16 / 7;
  background: var(--surface-3);
}
.home-res-cover img {
  /* 不让不同尺寸的原图撑开 16:7 的封面。 */
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.home-res-cover-ph {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 32px;
  color: var(--brand-tint-2);
}
.home-res-badge {
  position: absolute;
  top: 10px;
  left: 10px;
  background: var(--brand);
  color: var(--text-on-brand);
  font-size: 12px;
  padding: 2px 10px;
  border-radius: 10px;
}
.home-res-body {
  padding: 12px 14px 14px;
  text-align: left;
}
.home-res-name {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  font-weight: 600;
  color: var(--text);
}
.home-res-name img {
  width: 22px;
  height: 22px;
  border-radius: 4px;
  object-fit: cover;
}
.home-res-name i {
  color: var(--brand);
}
.home-res-summary {
  margin: 8px 0;
  font-size: 13px;
  color: var(--text-3);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  min-height: 2.9em;
}
.home-res-meta {
  display: flex;
  justify-content: space-between;
  font-size: 12px;
  color: var(--text-3);
}
.home-res-meta i {
  margin-right: 4px;
}
.home-res-more {
  margin-bottom: 10px;
}
@media (max-width: 1024px) {
  .home-res-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .home-res-grid {
    grid-template-columns: 1fr;
  }
}

.player-forum-carousel {
  margin-bottom: 30px;
  margin-top: 30px;
}

.forum-link {
  display: inline-block;
  background-color: var(--brand);
  color: var(--text-on-brand);
  padding: 12px 24px;
  border-radius: 6px;
  font-size: 16px;
  font-weight: 500;
  text-decoration: none;
  transition: all 0.3s ease;
  box-shadow: 0 4px 12px color-mix(in srgb, var(--brand) 30%, transparent);
}

.forum-link:hover {
  background-color: var(--brand-hover);
  transform: translateY(-2px);
  box-shadow: 0 6px 16px color-mix(in srgb, var(--brand) 40%, transparent);
}

/* 响应式设计 */
@media (max-width: 768px) {
  .why-choose-us {
    padding: 60px 0;
  }

  .home-content-title {
    font-size: 28px;
  }

  .home-content-subtitle {
    margin-bottom: 40px;
  }

  .why-choose-us-cards {
    grid-template-columns: 1fr;
    gap: 20px;
  }

  .why-card {
    padding: 30px 20px;
  }

  .join-us {
    padding: 60px 0;
  }

  .join-us-title {
    font-size: 28px;
  }

  .join-us-subtitle {
    margin-bottom: 40px;
  }

  .join-us-steps {
    grid-template-columns: 1fr;
    gap: 20px;
  }

  .join-step {
    padding: 25px 20px;
  }

  .server-address-value {
    justify-content: center;
  }

  .player-forum {
    padding: 60px 0;
  }

  .player-forum-carousel {
    margin-bottom: 20px;
  }

  .forum-link {
    padding: 10px 20px;
    font-size: 14px;
  }
}

/* ── 阵营内测提示横幅（首页内容区最上方，与菜单栏、下方内容保持间距；常驻显示） ── */
/* 外层整条白底：与下方 home-hero 白色背景衔接（页面 body 是 #f0f0f0 灰底，不包白底会把白底"挤下去"） */
.faction-banner-wrap {
  background-color: var(--surface);
  /* 顶部 16px 与绿色菜单栏保持间距（白底内）；下方间距由 home-hero 的 padding-top 提供 */
  padding: 16px 0 0;
}

.faction-banner {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 80%;
  margin: 0 auto;
  padding: 12px 18px;
  background-color: var(--info);
  color: var(--text-on-brand);
  font-size: 15px;
  font-weight: 500;
  text-align: center;
  white-space: nowrap;
  border-radius: 8px;
  box-shadow: 0 2px 10px color-mix(in srgb, var(--info) 30%, transparent);
}

.faction-banner-text {
  letter-spacing: 0.5px;
}

.faction-banner-link {
  margin-left: 8px;
  color: var(--text-on-brand);
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}

.faction-banner-link:hover {
  opacity: 0.9;
}

/* 移动端：横幅占满屏幕宽度，文字允许换行 */
@media (max-width: 768px) {
  .faction-banner-wrap {
    padding: 10px 0 0;
  }

  .faction-banner {
    width: 100%;
    padding: 10px 14px;
    font-size: 13px;
    white-space: normal;
    border-radius: 0;
    box-shadow: none;
  }
}

/* 横幅区域样式 */
.home-hero {
  position: relative;
  height: 100%;
  text-align: left;
  overflow: hidden;
  color: var(--text);
  background-color: var(--surface);
  padding-top: 100px;
}

.home-content {
  position: relative;
  height: 100%;
  text-align: center;
  overflow: hidden;
  color: var(--text);
  background-color: var(--surface);
}

.home-hero::before {
  content: "";
  position: absolute;
  top: 0;
  right: 0;
  width: 50%;
  height: 100%;
  background: radial-gradient(
    circle at 70% 30%,
    color-mix(in srgb, var(--brand) 10%, transparent) 0%,
    color-mix(in srgb, var(--brand) 0%, transparent) 70%
  );
  z-index: 0;
}

.hero-content {
  display: flex;
  align-items: top;
  gap: 300px;
  position: relative;
  z-index: 1;
  width: 80%;
  margin: 0 auto;
}

.hero-left {
  flex: 1;
  max-width: 600px;
}

.hero-right {
  flex: 1;
  max-width: 500px;
}

.hero-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background-color: color-mix(in srgb, var(--brand) 10%, transparent);
  color: var(--brand);
  padding: 8px 16px;
  border-radius: 20px;
  font-size: 14px;
  font-weight: 500;
  margin-bottom: 20px;
}

.hero-icon {
  font-size: 16px;
}

.hero-badge-text {
  font-size: 14px;
}

.hero h1 {
  font-size: 42px;
  font-weight: bold;
  color: var(--text);
  margin: 0 0 16px 0;
  line-height: 1.2;
}

.hero-title {
  font-size: 60px;
}

.hero-subtitle {
  font-size: 36px;
  color: var(--text-2);
  margin: 0 0 16px 0;
}

.hero-features {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-start;
  gap: 12px;
  margin: 0 0 24px 0;
}

.feature-tag {
  display: inline-block;
  background-color: color-mix(in srgb, var(--brand) 10%, transparent);
  color: var(--brand);
  padding: 8px 16px;
  border-radius: 20px;
  font-size: 14px;
  font-weight: 500;
  transition: all 0.3s ease;
}

.feature-tag:hover {
  background-color: color-mix(in srgb, var(--brand) 20%, transparent);
  transform: translateY(-2px);
  box-shadow: 0 2px 8px color-mix(in srgb, var(--brand) 20%, transparent);
}

.hero-description {
  font-size: 18px;
  color: var(--text-2);
  margin: 0 0 32px 0;
  line-height: 1.6;
}

/* 统计数据样式 */
.hero-stats {
  display: flex;
  align-items: center;
  gap: 30px;
  margin-bottom: 8px;
  padding: 20px 0;
  border-top: 1px solid var(--border-soft);
  border-bottom: 1px solid var(--border-soft);
}

.hero-stats-note {
  margin: 0 0 32px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-3);
  text-align: center;
}

.stat-item {
  text-align: center;
}

.stat-number {
  font-size: 24px;
  font-weight: bold;
  color: var(--text);
  margin-bottom: 4px;
}

.stat-label {
  font-size: 14px;
  color: var(--text-3);
}

.stat-divider {
  width: 1px;
  height: 40px;
  background-color: var(--border-soft);
}

/* 按钮区域样式 */
.hero-buttons {
  display: flex;
  gap: 16px;
  margin-bottom: 20px;
}

.btn {
  padding: 12px 24px;
  border-radius: 6px;
  font-size: 16px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.3s ease;
  border: none;
  text-decoration: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.btn-primary {
  background-color: var(--brand);
  color: var(--text-on-brand);
}

.btn-primary:hover {
  background-color: var(--brand-hover);
  transform: translateY(-2px);
  box-shadow: 0 4px 12px color-mix(in srgb, var(--brand) 30%, transparent);
}

.btn-secondary {
  background-color: var(--surface-3);
  color: var(--text);
  border: 1px solid var(--border-soft);
}

.btn-secondary:hover {
  background-color: var(--surface-hover);
  transform: translateY(-2px);
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

/* 右侧图片区域样式 */
.hero-image-container {
  position: relative;
  border-radius: 8px;
  overflow: hidden;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.15);
  margin-bottom: 24px;
  cursor: pointer;
  transition: transform 0.3s ease;
}

.hero-image-container:hover {
  transform: translateY(-4px);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.2);
}

.hero-image {
  width: 100%;
  height: auto;
  display: block;
  border-radius: 8px;
}

.hero-image-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: linear-gradient(
    to top,
    rgba(0, 0, 0, 0.7),
    rgba(0, 0, 0, 0.3),
    transparent
  );
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  opacity: 0;
  transition: opacity 0.3s ease;
}

.hero-image-container:hover .hero-image-overlay {
  opacity: 1;
}

.hero-image-play {
  width: 100px;
  height: 100px;
  border-radius: 50%;
  background: color-mix(in srgb, var(--brand) 90%, transparent);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-on-brand);
  cursor: pointer;
  transition: all 0.3s ease;
  margin-bottom: 20px;
}

.hero-image-play:hover {
  transform: scale(1.1);
  background: var(--brand);
  box-shadow: 0 4px 16px color-mix(in srgb, var(--brand) 40%, transparent);
}

.hero-video-title {
  color: white;
  font-size: 18px;
  font-weight: 600;
  text-align: center;
  padding: 0 20px;
  text-shadow: 0 2px 4px rgba(0, 0, 0, 0.5);
  margin-top: 10px;
}

/* QQ群区域样式 */
.hero-qq-container {
  background-color: var(--surface);
  border-radius: 8px;
  padding: 20px;
  text-align: center;
}

.hero-qq-title {
  font-size: 16px;
  font-weight: bold;
  color: var(--text);
  margin-bottom: 16px;
}

.hero-qq-qrcode {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.hero-qq-qrcode img {
  border-radius: 4px;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
}

.hero-qq-qrcode p {
  font-size: 14px;
  color: var(--text-2);
  margin: 0;
}

.hero-link-container {
  margin-bottom: 20px;
  margin-top: 150px;
}

.hero-join-us {
  font-size: 20px;
  margin-bottom: 20px;
  margin: 0 auto;
  width: 100%;
  text-align: center;
  background-color: var(--info-soft);
  color: var(--info);
}

.hero-join-us:hover {
  background-color: var(--info-soft);
  color: var(--info);
}

/* 响应式设计 */
@media (max-width: 1200px) {
  .home-hero::before {
    background: var(--surface);
  }

  .hero-content {
    gap: 40px;
  }

  .hero-link-container {
    margin-top: 0px;
  }

  .hero-image-play {
    width: 80px;
    height: 80px;
  }

  .hero-join-us {
    font-size: 16px;
  }

  .home-hero h1 {
    font-size: 36px;
  }

  .hero-stats {
    gap: 20px;
  }
}

@media (max-width: 992px) {
  .home-hero::before {
    background: var(--surface);
  }

  .hero-content {
    flex-direction: column;
    text-align: center;
  }

  .hero-link-container {
    margin-top: 0px;
  }

  .hero-image-play {
    width: 80px;
    height: 80px;
  }

  .hero-left,
  .hero-right {
    max-width: 100%;
  }

  .hero-right {
    margin-top: 40px;
  }

  .hero-buttons {
    justify-content: center;
  }

  .hero-stats {
    justify-content: center;
  }
}

@media (max-width: 768px) {
  .home-hero::before {
    background: var(--surface);
  }

  .home-hero {
    padding: 40px 0;
  }

  .hero-link-container {
    margin-top: 0px;
  }
  .hero-image-play {
    width: 80px;
    height: 80px;
  }

  .home-hero h1 {
    font-size: 28px;
  }

  .hero-subtitle {
    font-size: 16px;
  }

  .hero-features,
  .hero-description {
    font-size: 14px;
  }

  .hero-stats {
    flex-wrap: wrap;
    gap: 15px;
  }

  .stat-item {
    min-width: 80px;
  }

  .stat-number {
    font-size: 20px;
  }

  .stat-label {
    font-size: 12px;
  }

  .hero-buttons {
    flex-direction: column;
    align-items: center;
  }

  .btn {
    width: 200px;
  }

  /* 服务器地址卡片 */
  .server-address-card { height: 750px; }
}

@media (max-width: 480px) {
  .home-hero::before {
    background: var(--surface);
  }

  .home-hero h1 {
    font-size: 24px;
  }

  .hero-link-container {
    margin-top: 0px;
  }

  .hero-image-play {
    width: 80px;
    height: 80px;
  }

  .hero-stats {
    padding: 15px 0;
  }

  .hero-qq-qrcode img {
    width: 100px;
    height: 100px;
  }
}

/* 步骤图标：跟随主题色（SVG fill 已改为 currentColor，此处提供颜色来源） */
.icon {
  color: var(--brand);
}
</style>

<style scoped>
/* ═══════════════════════════════════════════════════════════════════════
   ASTRAL 视觉重做层 · 2026-12-22
   目标：从「朴素的 Minecraft 资料站」升级为「有质感的星际游戏社区官网」。
   - 首屏：沉浸式深空主视觉（极光 + 网格 + 玻璃卡片），强对比、强记忆点
   - 内容区：通透浅色底 + 大圆角卡片 + 细描边 + 分层阴影
   - 全部走主题令牌，浅色 / 深色双主题即时切换，不写死单一主题色
   - 全断点适配，窄屏无横向滚动
   本块位于原样式之后，同源同权重规则以后者为准，做增量覆盖，不动旧逻辑。
   ═══════════════════════════════════════════════════════════════════════ */

.home-container {
  --xq-ink: #0a1020;
  --xq-ink-2: #131c33;
  --xq-glow: color-mix(in srgb, var(--brand) 45%, transparent);
  --xq-glow-strong: color-mix(in srgb, var(--brand) 65%, transparent);
  --xq-glass-line: rgba(255, 255, 255, 0.14);
  --xq-glass-text: rgba(226, 232, 240, 0.72);
  overflow-x: hidden;
}
[data-theme='dark'] .home-container {
  --xq-ink: #050810;
  --xq-ink-2: #0b1322;
  --xq-glow: color-mix(in srgb, var(--brand) 55%, transparent);
  --xq-glow-strong: color-mix(in srgb, var(--brand) 72%, transparent);
  --xq-glass-line: rgba(255, 255, 255, 0.12);
  --xq-glass-text: rgba(203, 213, 225, 0.68);
}

/* ── 赛季横幅：胶囊化 + 渐变 ── */
.faction-banner-wrap {
  background: transparent;
  padding: 18px 0 0;
}
.faction-banner {
  width: min(1080px, 92%);
  padding: 12px 22px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 999px;
  background: linear-gradient(110deg, color-mix(in srgb, var(--info) 88%, #4f46e5), var(--info));
  box-shadow: 0 12px 30px color-mix(in srgb, var(--info) 28%, transparent);
  font-size: 14px;
  letter-spacing: 0.2px;
}

/* ── 首屏：深空主视觉 ── */
.home-hero {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  padding: 92px 0 72px;
  background: var(--xq-ink);
  color: #f8fafc;
}
.home-hero::before {
  content: '';
  position: absolute;
  inset: 0;
  /* 旧规则里有 width:50% / right:0，若不显式覆盖会在首屏正中留下一条竖边界 */
  width: 100%;
  height: 100%;
  z-index: -1;
  background:
    radial-gradient(ellipse 55% 72% at 10% 6%, color-mix(in srgb, var(--brand) 28%, transparent), transparent 68%),
    radial-gradient(ellipse 48% 62% at 92% 16%, rgba(99, 102, 241, 0.26), transparent 70%),
    radial-gradient(ellipse 62% 58% at 68% 100%, rgba(6, 182, 212, 0.16), transparent 72%),
    linear-gradient(160deg, var(--xq-ink) 0%, var(--xq-ink-2) 52%, var(--xq-ink) 100%);
}
.home-hero::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  background-image:
    linear-gradient(rgba(148, 163, 184, 0.07) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.07) 1px, transparent 1px);
  background-size: 48px 48px;
  -webkit-mask-image: linear-gradient(to bottom, rgba(0, 0, 0, 0.7), transparent 88%);
  mask-image: linear-gradient(to bottom, rgba(0, 0, 0, 0.7), transparent 88%);
}
.hero-content {
  display: grid;
  grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
  align-items: center;
  gap: 60px;
  width: min(1200px, 86%);
  margin: 0 auto;
}
.hero-left,
.hero-right {
  max-width: none;
}

/* 徽章：玻璃药丸 + 呼吸绿点 */
.hero-badge {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 8px 16px 8px 13px;
  margin-bottom: 26px;
  border: 1px solid var(--xq-glass-line);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.07);
  box-shadow: 0 6px 22px rgba(0, 0, 0, 0.2);
}
.hero-live-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #34d399;
  box-shadow: 0 0 0 4px rgba(52, 211, 153, 0.16), 0 0 12px #34d399;
}
.hero-icon { color: #6ee7b7; font-weight: 700; font-size: 13px; }
.hero-badge-sep { width: 1px; height: 12px; background: rgba(255, 255, 255, 0.25); }
.hero-badge-text { color: #cbd5e1; font-size: 13px; }

/* 标题 / 副标题 */
.hero-title {
  font-size: clamp(40px, 5vw, 68px);
  font-weight: 800;
  line-height: 1.12;
  letter-spacing: -2px;
  color: #fff;
  margin: 0 0 18px;
  text-shadow: 0 12px 40px rgba(0, 0, 0, 0.35);
}
.hero-title span {
  background: linear-gradient(100deg, #a7f3d0, #34d399 50%, #22d3ee);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
  filter: drop-shadow(0 4px 18px rgba(52, 211, 153, 0.35));
}
.hero-subtitle {
  font-size: clamp(18px, 2.1vw, 26px);
  font-weight: 500;
  line-height: 1.5;
  color: var(--xq-glass-text);
  letter-spacing: -0.3px;
  margin: 0 0 28px;
}

/* 特性胶囊 */
.hero-features { gap: 10px; margin: 0 0 26px; }
.feature-tag {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 14px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.06);
  color: #dbe3ef;
  font-size: 13px;
  font-weight: 500;
}
.feature-tag::before {
  content: '';
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--brand-tint-2, #6ee7b7);
}
.feature-tag:hover {
  transform: translateY(-2px);
  background: rgba(255, 255, 255, 0.12);
  border-color: rgba(110, 231, 183, 0.5);
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25);
}

.hero-description {
  max-width: 580px;
  font-size: 15px;
  line-height: 1.95;
  color: var(--xq-glass-text);
  margin: 0 0 34px;
}

/* 按钮 */
.hero-buttons { gap: 14px; margin-bottom: 34px; }
.btn {
  padding: 14px 28px;
  border-radius: 12px;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 0.2px;
}
.btn-primary {
  background: linear-gradient(135deg, color-mix(in srgb, var(--brand) 70%, #22d3ee), var(--brand));
  color: var(--text-on-brand);
  border: 1px solid color-mix(in srgb, var(--brand) 55%, white);
  box-shadow: 0 10px 28px var(--xq-glow), inset 0 1px 0 rgba(255, 255, 255, 0.28);
}
.btn-primary:hover {
  background: linear-gradient(135deg, color-mix(in srgb, var(--brand) 55%, #22d3ee), var(--brand-hover));
  transform: translateY(-3px);
  box-shadow: 0 16px 36px var(--xq-glow-strong);
}
.btn-secondary {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.22);
  color: #e2e8f0;
}
.btn-secondary:hover {
  background: rgba(255, 255, 255, 0.14);
  border-color: rgba(255, 255, 255, 0.4);
  color: #fff;
  transform: translateY(-3px);
}

/* 统计玻璃面板 */
.hero-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  align-items: center;
  gap: 0;
  padding: 22px 8px;
  margin-bottom: 8px;
  border: 1px solid var(--xq-glass-line);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.05);
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.22);
}
.stat-item { padding: 0 6px; }
.stat-number {
  font-family: var(--font-mono);
  font-size: clamp(20px, 2.2vw, 30px);
  font-weight: 800;
  letter-spacing: -1px;
  color: #fff;
  text-shadow: 0 0 24px var(--xq-glow);
}
.stat-label { font-size: 12px; color: rgba(203, 213, 225, 0.62); letter-spacing: 0.3px; }
/* 统计项改为 4 列网格：竖线改由 stat-item 的左边框承担，
   避免 .stat-divider 作为独立元素占用网格单元导致折行。 */
.stat-divider { display: none; }
.stat-item ~ .stat-item { border-left: 1px solid rgba(255, 255, 255, 0.14); }
.hero-stats-note {
  margin: 12px 0 0;
  font-size: 11px;
  line-height: 1.5;
  color: rgba(148, 163, 184, 0.58);
}
.hero-scroll-cue {
  position: relative;
  width: 24px;
  height: 38px;
  margin: 30px auto 0;
  border: 1px solid rgba(255, 255, 255, 0.25);
  border-radius: 999px;
}
.hero-scroll-cue span {
  position: absolute;
  top: 7px;
  left: 50%;
  width: 3px;
  height: 8px;
  border-radius: 2px;
  background: #6ee7b7;
  animation: xq-scroll 1.8s ease-in-out infinite;
}
@keyframes xq-scroll {
  0%, 100% { opacity: 0.3; transform: translate(-50%, 0); }
  50% { opacity: 1; transform: translate(-50%, 10px); }
}

/* 右侧：QQ 胶囊 + 视频封面 */
.hero-link-container { margin: 0 0 18px; }
.hero-join-us {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: auto;
  margin: 0 auto;
  padding: 9px 20px;
  border: 1px solid rgba(110, 231, 183, 0.35);
  border-radius: 999px;
  background: rgba(52, 211, 153, 0.1);
  color: #a7f3d0;
  font-size: 13px;
  font-weight: 600;
}
.hero-join-us::before { display: none; }
.hero-join-us:hover {
  background: rgba(52, 211, 153, 0.18);
  color: #d1fae5;
  transform: translateY(-2px);
}
.hero-image-container {
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 20px;
  box-shadow: 0 30px 70px rgba(0, 0, 0, 0.45), 0 0 0 6px rgba(255, 255, 255, 0.03);
  margin-bottom: 0;
}
.hero-image,
.hero-image-overlay { border-radius: 19px; }
.hero-image-play {
  width: 84px;
  height: 84px;
  background: rgba(255, 255, 255, 0.95);
  color: #0f766e;
  box-shadow: 0 10px 40px rgba(0, 0, 0, 0.4);
}
.hero-image-play svg { width: 30px; height: 30px; }
.hero-image-play:hover { transform: scale(1.08); background: #fff; }

/* ── 内容区 ── */
.home-content { background: var(--bg-page); padding: 12px 0 24px; }
.faction-showcase,
.why-choose-us,
.join-us,
.server-address { padding: 72px 0; margin: 0; }
.home-content-title {
  position: relative;
  font-size: clamp(28px, 3.2vw, 42px);
  font-weight: 800;
  letter-spacing: -1px;
  line-height: 1.25;
  color: var(--text);
  margin: 0 0 14px;
  padding-top: 18px;
}
.home-content-title::before {
  content: attr(data-eyebrow);
  display: block;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 2.5px;
  color: var(--brand);
  margin-bottom: 10px;
}
.home-content-title::after {
  content: '';
  position: absolute;
  top: 0;
  left: 50%;
  transform: translateX(-50%);
  width: 44px;
  height: 3px;
  border-radius: 3px;
  background: linear-gradient(90deg, var(--brand), var(--brand-tint-2));
}
.home-content-subtitle {
  max-width: 760px;
  margin: 0 auto 40px;
  font-size: 16px;
  line-height: 1.8;
  color: var(--text-2);
}

/* 阵营卡片：图片铺底 + 渐变遮罩 + 文字压层 */
.faction-cards { max-width: 1080px; gap: 28px; }
.faction-poster {
  position: relative;
  border: none;
  border-radius: 20px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.16);
  transition: transform 0.35s cubic-bezier(0.2, 0.8, 0.2, 1), box-shadow 0.35s ease;
}
.faction-poster:hover {
  transform: translateY(-8px);
  box-shadow: 0 28px 64px rgba(15, 23, 42, 0.24);
}
.faction-poster::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: 1;
  pointer-events: none;
  border-radius: 20px;
  background: linear-gradient(135deg, rgba(245, 158, 11, 0.3), transparent 58%);
}
.faction-poster-dusk::before {
  background: linear-gradient(135deg, rgba(124, 58, 237, 0.34), transparent 58%);
}
.faction-poster-img:not([src]) { visibility: hidden; }
.faction-poster-img {
  aspect-ratio: 16 / 9;
  border-bottom: none;
  transition: transform 0.6s ease;
}
.faction-poster:hover .faction-poster-img { transform: scale(1.05); }
.faction-poster-info {
  position: absolute;
  inset: auto 0 0 0;
  z-index: 2;
  padding: 64px 26px 26px;
  text-align: left;
  color: #fff;
  background: linear-gradient(to top, rgba(3, 7, 18, 0.95), rgba(3, 7, 18, 0.6) 58%, transparent);
}
.faction-poster-name {
  font-size: 24px;
  font-weight: 800;
  margin: 0 0 6px;
  color: #fff !important;
}
.faction-poster-dawn .faction-poster-name i { color: #fbbf24; }
.faction-poster-dusk .faction-poster-name i { color: #c4b5fd; }
.faction-poster-slogan { color: rgba(255, 255, 255, 0.78); font-size: 13px; }
.faction-poster-call { color: #6ee7b7 !important; font-size: 13px; }
.faction-poster-dusk .faction-poster-call { color: #c4b5fd !important; }

/* 通用卡片升级 */
.why-card,
.join-step {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--border-soft);
  border-radius: 18px;
  background: var(--surface);
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.06);
}
.why-card::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: linear-gradient(90deg, var(--brand), var(--brand-tint-2));
}
.why-card:hover,
.join-step:hover {
  transform: translateY(-8px);
  border-color: color-mix(in srgb, var(--brand) 42%, var(--border-soft));
  box-shadow: 0 22px 50px rgba(15, 23, 42, 0.13);
}
.why-card { padding: 36px 28px 32px; }
.why-card-icon { width: 68px; height: 68px; border-radius: 18px; margin-bottom: 22px; }
.why-card-title { font-size: 18px; font-weight: 700; margin-bottom: 10px; }
.why-card-description { font-size: 14px; line-height: 1.75; }

/* 加入步骤 */
.join-us-steps { gap: 22px; margin: 44px 0 0; }
.join-step { padding: 32px 22px 28px; }
.join-step-number {
  top: -14px;
  width: 32px;
  height: 32px;
  font-size: 14px;
  background: linear-gradient(135deg, var(--brand), var(--brand-active));
  box-shadow: 0 6px 16px var(--xq-glow);
}
.join-step-icon { width: 64px; height: 64px; border-radius: 18px; }

/* 玩家指南 / 论坛 / 资源 / 状态 */
.wiki-landing {
  padding: 40px 32px 44px;
  margin: 0 20px 40px;
  border: 1px solid var(--border-soft);
  border-radius: 22px;
  background: var(--surface);
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.05);
}
.wiki-landing-links a {
  padding: 11px 18px;
  border-radius: 10px;
  background: var(--surface-2);
  font-weight: 500;
}
.wiki-landing-links a:hover {
  background: var(--brand-tint);
  border-color: var(--brand-tint-2);
  transform: translateY(-2px);
  box-shadow: 0 6px 16px color-mix(in srgb, var(--brand) 14%, transparent);
}
.player-forum { padding: 40px 20px; margin: 0; }
.player-forum-carousel { display: flex; justify-content: center; }
.player-forum-carousel > * { width: 100% !important; max-width: 860px !important; }
.forum-link {
  padding: 13px 28px;
  border-radius: 12px;
  font-weight: 700;
  background: linear-gradient(135deg, color-mix(in srgb, var(--brand) 75%, #22d3ee), var(--brand));
  box-shadow: 0 10px 24px var(--xq-glow);
}
.forum-link:hover {
  transform: translateY(-3px);
  box-shadow: 0 16px 32px var(--xq-glow-strong);
}
.home-resources { padding: 12px 20px 0; margin: 0 20px 40px; }
.home-res-card { border-radius: 16px; }
.server-address-text { font-family: var(--font-mono); }
.server-address { padding-bottom: 80px; }
.server-address-card {
  border: 1px solid var(--border-soft);
  border-radius: 18px;
  background: var(--surface);
  box-shadow: 0 14px 40px rgba(15, 23, 42, 0.08);
}

/* ── 响应式 ── */
@media (max-width: 992px) {
  .hero-content {
    grid-template-columns: 1fr;
    gap: 44px;
    width: min(680px, 90%);
    text-align: center;
  }
  .hero-right { max-width: 560px; margin: 0 auto; }
  .hero-features,
  .hero-buttons,
  .hero-stats { justify-content: center; }
  .hero-description { margin-left: auto; margin-right: auto; }
  .hero-scroll-cue { display: none; }
}
@media (max-width: 768px) {
  .home-hero { padding: 64px 0 56px; }
  .hero-content { width: 90%; }
  .hero-title { font-size: clamp(32px, 8vw, 44px); letter-spacing: -1px; }
  .hero-subtitle { font-size: 17px; }
  .hero-description { font-size: 14px; }
  .hero-stats {
    grid-template-columns: repeat(2, 1fr);
    gap: 18px 0;
    padding: 20px 8px;
  }
  .stat-divider { display: none; }
  .btn { padding: 12px 22px; font-size: 14px; }
  .hero-buttons { flex-direction: column; align-items: center; }
  .hero-buttons .btn { width: 100%; max-width: 300px; }
  .home-content-title { font-size: 28px; }
  .home-content-subtitle { font-size: 14px; margin-bottom: 32px; }
  .faction-showcase,
  .why-choose-us,
  .join-us,
  .server-address { padding: 56px 0; }
  .faction-poster-info { padding: 48px 18px 20px; }
  .faction-poster-name { font-size: 20px; }
  .wiki-landing { margin: 0 12px 32px; padding: 30px 18px; }
  .home-resources { margin: 0 12px 32px; padding: 0; }
  .home-forum-grid {
    grid-template-columns: 1fr;
    gap: 12px;
  }
  .home-forum-status {
    min-height: 108px;
    padding: 22px 16px;
    text-align: center;
  }
  .home-forum-post :deep(.thumb) {
    width: 78px;
    height: 78px;
  }
  .home-forum-post :deep(.post-stats) {
    gap: 10px;
  }
}

@media (max-width: 480px) {
  .hero-badge { font-size: 11px; padding: 7px 12px; }
  .hero-title { font-size: 30px; }
  .hero-subtitle { font-size: 16px; }
  .hero-description { font-size: 13px; }
  .stat-number { font-size: 20px; }
  .stat-label { font-size: 11px; }
}
</style>

<style scoped>
/* ═══════════════════════════════════════════════════════════════════════
   ASTRAL MOTION LAYER · 2026-12-22 第二轮「大胆加特效」
   - 实时 Canvas 星野 + 流星（HeroCanvas.vue）
   - 流动极光光团 / 指针聚光 / 漂浮 Minecraft 体素 / 前景视差
   - 标题流光、按钮扫光与涟漪、状态呼吸灯
   - 无缝能量跑马灯
   - 卡片鼠标跟随光斑 + 3D 倾斜 + 扫光边框
   - 全站滚动入场编排（v-reveal）与数字滚动
   移动端自动降级：关闭体素/聚光/3D 倾斜，保留核心动效；
   prefers-reduced-motion 由 style.css 全局压停所有动画。
   ═══════════════════════════════════════════════════════════════════════ */

/* ── 首屏装饰层 ── */
.home-hero {
  min-height: 92vh;
  display: flex;
  align-items: center;
  padding: 88px 0 76px;
}
.hero-aurora {
  position: absolute;
  inset: 0;
  z-index: 0;
  overflow: hidden;
  pointer-events: none;
}
.aurora-blob {
  position: absolute;
  display: block;
  border-radius: 50%;
  /* 径向渐变已自带柔边，避免为整层极光额外做大半径模糊。 */
  opacity: 0.32;
}
.aurora-1 {
  width: 52vw;
  height: 52vw;
  max-width: 720px;
  max-height: 720px;
  left: -14vw;
  top: -18vw;
  background: radial-gradient(circle, color-mix(in srgb, var(--brand) 60%, #22d3ee), transparent 68%);
  animation: xq-aurora-a 18s ease-in-out infinite alternate;
}
.aurora-2 {
  width: 46vw;
  height: 46vw;
  max-width: 640px;
  max-height: 640px;
  right: -10vw;
  top: 4vw;
  background: radial-gradient(circle, rgba(124, 58, 237, 0.55), transparent 68%);
  animation: xq-aurora-b 22s ease-in-out infinite alternate;
}
.aurora-3 {
  width: 44vw;
  height: 30vw;
  max-width: 620px;
  left: 28vw;
  bottom: -16vw;
  background: radial-gradient(circle, rgba(6, 182, 212, 0.42), transparent 70%);
  animation: xq-aurora-c 16s ease-in-out infinite alternate;
}
@keyframes xq-aurora-a {
  from { transform: translate3d(0, 0, 0) scale(1); }
  to { transform: translate3d(8vw, 6vw, 0) scale(1.18); }
}
@keyframes xq-aurora-b {
  from { transform: translate3d(0, 0, 0) scale(1.1); }
  to { transform: translate3d(-7vw, 8vw, 0) scale(0.92); }
}
@keyframes xq-aurora-c {
  from { transform: translate3d(0, 0, 0) scale(0.95); }
  to { transform: translate3d(-10vw, -5vw, 0) scale(1.15); }
}

/* 指针聚光：跟随鼠标的柔和大光晕 */
.hero-spotlight {
  position: absolute;
  top: -50%;
  left: -50%;
  width: 100%;
  height: 100%;
  transform: translate3d(50%, 40%, 0);
  z-index: 0;
  pointer-events: none;
  background: radial-gradient(
    520px circle,
    color-mix(in srgb, var(--brand) 14%, transparent),
    transparent 68%
  );
}

/* Minecraft 体素：纯 CSS 3D 立方体，缓慢自转漂浮 */
.voxel-field {
  position: absolute;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  perspective: 900px;
}
.voxel {
  --s: 24px;
  position: absolute;
  width: var(--s);
  height: var(--s);
  transform-style: preserve-3d;
  animation: xq-voxel-spin 14s linear infinite, xq-voxel-float 7s ease-in-out infinite alternate;
  opacity: 0.55;
}
.voxel i {
  position: absolute;
  inset: 0;
  border: 1px solid color-mix(in srgb, var(--brand) 65%, white);
  background: color-mix(in srgb, var(--brand) 14%, transparent);
  box-shadow: inset 0 0 12px color-mix(in srgb, var(--brand) 30%, transparent);
}
.voxel i:nth-child(1) { transform: translateZ(calc(var(--s) / 2)); }
.voxel i:nth-child(2) { transform: rotateY(180deg) translateZ(calc(var(--s) / 2)); }
.voxel i:nth-child(3) { transform: rotateY(90deg) translateZ(calc(var(--s) / 2)); }
.voxel i:nth-child(4) { transform: rotateY(-90deg) translateZ(calc(var(--s) / 2)); }
.voxel i:nth-child(5) { transform: rotateX(90deg) translateZ(calc(var(--s) / 2)); }
.voxel i:nth-child(6) { transform: rotateX(-90deg) translateZ(calc(var(--s) / 2)); }
.voxel-a { --s: 26px; left: 6%; top: 18%; animation-duration: 16s, 8s; }
.voxel-b { --s: 16px; right: 8%; bottom: 16%; animation-duration: 12s, 6s; animation-delay: -4s, -2s; }
.voxel-c { --s: 20px; right: 46%; top: 8%; animation-duration: 19s, 9s; animation-delay: -8s, -3s; opacity: 0.35; }
@keyframes xq-voxel-spin {
  from { transform: rotateX(-20deg) rotateY(0deg); }
  to { transform: rotateX(340deg) rotateY(360deg); }
}
@keyframes xq-voxel-float {
  from { translate: 0 -12px; }
  to { translate: 0 16px; }
}

/* 前景随指针做轻微视差 */
.hero-content {
  z-index: 1;
  transition: transform 0.35s ease-out;
}

/* 呼吸状态灯 + 扩散涟漪 */
.hero-live-dot { position: relative; }
.hero-live-dot::after {
  content: '';
  position: absolute;
  inset: -4px;
  border-radius: 50%;
  border: 1px solid #34d399;
  animation: xq-radar 2.2s ease-out infinite;
}
@keyframes xq-radar {
  0% { transform: scale(0.8); opacity: 0.85; }
  100% { transform: scale(2.8); opacity: 0; }
}

/* 标题流光：背景缓慢平移 */
.hero-title span {
  background-size: 220% auto;
  animation: xq-title-flow 6s ease-in-out infinite alternate;
}
@keyframes xq-title-flow {
  from { background-position: 0% center; }
  to { background-position: 100% center; }
}

/* 按钮扫光 + 按下涟漪 */
.btn-shine {
  position: relative;
  overflow: hidden;
  isolation: isolate;
}
.btn-shine::before {
  content: '';
  position: absolute;
  top: -60%;
  left: -80%;
  width: 45%;
  height: 220%;
  transform: skewX(-24deg);
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.45), transparent);
  animation: xq-sweep 4.5s ease-in-out infinite;
  pointer-events: none;
}
.btn-shine::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  box-shadow: 0 0 0 0 color-mix(in srgb, var(--brand) 55%, transparent);
  opacity: 0;
  pointer-events: none;
}
.btn-shine:active::after {
  animation: xq-ripple 0.5s ease-out;
}
.btn-shine > span { position: relative; z-index: 1; }
@keyframes xq-sweep {
  0%, 62% { transform: translateX(0) skewX(-24deg); }
  100% { transform: translateX(490%) skewX(-24deg); }
}
@keyframes xq-ripple {
  from { opacity: 0.7; box-shadow: 0 0 0 0 color-mix(in srgb, var(--brand) 55%, transparent); }
  to { opacity: 0; box-shadow: 0 0 0 22px transparent; }
}

/* 统计卡：流光描边 + 数字微发光 */
.hero-stats {
  position: relative;
  border: 1px solid transparent;
  background:
    linear-gradient(rgba(10, 16, 32, 0.72), rgba(10, 16, 32, 0.72)) padding-box,
    linear-gradient(90deg, var(--brand), #22d3ee, #a78bfa, var(--brand)) border-box;
}
.hero-stats::after {
  content: '';
  position: absolute;
  inset: -1px;
  border-radius: inherit;
  pointer-events: none;
  box-shadow: 0 0 26px var(--xq-glow);
  animation: xq-panel-glow 8s ease-in-out infinite;
}
@keyframes xq-panel-glow {
  0%, 100% { opacity: 0; }
  50% { opacity: 1; }
}

/* 右侧宣传视频：呼吸光环 + 悬浮 */
.hero-image {
  animation: xq-float-card 6s ease-in-out infinite;
}
@keyframes xq-float-card {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-8px); }
}
.hero-image-container:hover .hero-image { animation-play-state: paused; }

/* ── 卡片：鼠标跟随光斑 + 3D 倾斜 + 流光 ── */
.tilt-card {
  --mx: 50%;
  --my: 50%;
  --rx: 0deg;
  --ry: 0deg;
  position: relative;
  transform-style: preserve-3d;
  transition:
    transform 0.35s cubic-bezier(0.2, 0.8, 0.2, 1),
    box-shadow 0.35s ease,
    border-color 0.35s ease;
}
.tilt-card::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  pointer-events: none;
  opacity: 0;
  background: radial-gradient(
    360px circle at var(--mx) var(--my),
    color-mix(in srgb, var(--brand) 18%, transparent),
    transparent 65%
  );
  transition: opacity 0.3s ease;
  z-index: 3;
}
.tilt-card.is-revealed:hover {
  transform: perspective(1000px) rotateX(var(--rx)) rotateY(var(--ry)) translateY(-8px);
}
.tilt-card:hover::after { opacity: 1; }

/* 阵营海报 hover 扫光 */
.faction-poster::after {
  content: '';
  position: absolute;
  top: 0;
  left: -60%;
  width: 40%;
  height: 100%;
  transform: skewX(-18deg);
  background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.24), transparent);
  pointer-events: none;
  z-index: 4;
  transition: left 0.75s ease;
  opacity: 0;
}
.faction-poster:hover::after { left: 130%; opacity: 1; }

/* 板块标题下划线呼吸 */
.home-content-title::after { animation: xq-bar-pulse 3.2s ease-in-out infinite; }
@keyframes xq-bar-pulse {
  0%, 100% { transform: translateX(-50%) scaleX(1); opacity: 0.85; }
  50% { transform: translateX(-50%) scaleX(1.55); opacity: 1; }
}

/* 优势图标轻浮 */
.why-card-icon { animation: xq-icon-bob 4s ease-in-out infinite; }
.why-card:nth-child(2) .why-card-icon { animation-delay: -1s; }
.why-card:nth-child(3) .why-card-icon { animation-delay: -2s; }
.why-card:nth-child(4) .why-card-icon { animation-delay: -3s; }
@keyframes xq-icon-bob {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-5px); }
}

/* 步骤序号呼吸光环 */
.join-step-number::after {
  content: '';
  position: absolute;
  inset: -4px;
  border-radius: 50%;
  border: 1px solid var(--brand);
  opacity: 0;
  animation: xq-step-ring 3s ease-out infinite;
}
.join-step:nth-child(2) .join-step-number::after { animation-delay: 0.6s; }
.join-step:nth-child(3) .join-step-number::after { animation-delay: 1.2s; }
.join-step:nth-child(4) .join-step-number::after { animation-delay: 1.8s; }
.join-step:nth-child(5) .join-step-number::after { animation-delay: 2.4s; }
@keyframes xq-step-ring {
  0% { transform: scale(0.85); opacity: 0.7; }
  70%, 100% { transform: scale(1.75); opacity: 0; }
}

/* ── 移动端降级 ── */
@media (max-width: 768px) {
  .home-hero { min-height: auto; padding: 56px 0 48px; }
  .voxel-field,
  .hero-spotlight { display: none; }
  .aurora-blob { opacity: 0.22; }
  .hero-content { transform: none !important; }
  .tilt-card.is-revealed:hover { transform: none; }
  .tilt-card::after { display: none; }
}
</style>

<style scoped>
/* ═══════════════════════════════════════════════════════════════════════
   ASTRAL UNITY LAYER · 2026-12-25「协调性 + 炫酷交互」总收口
   解决：糖果导航 / 星空首屏 / 泡泡壁纸内容区 / 像素控件 四套语言打架。
   统一为「深空玻璃外壳 + 干净星光内容画布 + 品牌霓虹描边」一套系统。
   ═══════════════════════════════════════════════════════════════════════ */

/* 1) 首屏与横幅无缝衔接，消灭导航下方意外露出的背景照片条 */
.faction-banner-wrap {
  background: #0a1120;
  padding: 16px 0 14px;
}
.faction-banner {
  width: min(1120px, 88%);
  background: linear-gradient(110deg,
    color-mix(in srgb, var(--info) 85%, #1d4ed8),
    color-mix(in srgb, var(--info) 65%, #7c3aed));
  box-shadow: 0 10px 30px color-mix(in srgb, var(--info) 26%, transparent),
    inset 0 1px 0 rgba(255, 255, 255, 0.28);
}
.home-hero { padding-top: 64px; }

/* 2) 内容画布：去掉廉价泡泡壁纸，改干净冷调星光网格（浅/深各一套） */
.home-content {
  background-color: var(--bg-page);
  background-image:
    radial-gradient(ellipse 70% 42% at 50% 0%, color-mix(in srgb, var(--brand) 9%, transparent), transparent 70%),
    radial-gradient(rgba(100, 116, 139, 0.16) 1px, transparent 1px);
  background-size: auto, 28px 28px;
  background-attachment: scroll, scroll;
}
[data-theme='dark'] .home-content {
  background-color: #080d18;
  background-image:
    radial-gradient(ellipse 70% 42% at 50% 0%, color-mix(in srgb, var(--brand) 14%, transparent), transparent 70%),
    radial-gradient(rgba(148, 163, 184, 0.12) 1px, transparent 1px);
}

/* 3) 节奏收紧：消除巨型空白，让页面有密度与层次 */
.faction-showcase,
.why-choose-us,
.join-us,
.server-address { padding: 56px 0; }
.faction-showcase { padding-top: 64px; }
.home-content-subtitle { margin-bottom: 28px; }
.home-content-title { margin-bottom: 10px; }
.faction-beta-btn { margin-bottom: 28px; }
.join-us-steps { margin-top: 32px; }
.why-choose-us-cards { margin-top: 28px; }
.player-forum { padding: 48px 20px; }
.home-resources { padding: 0 20px; margin-top: 0; }
.wiki-landing { padding: 34px 28px 38px; margin-bottom: 40px; }
.server-address { padding-bottom: 64px; }

/* 4) 宽屏不散：内容最大宽度收敛，2547px 下依然饱满 */
.hero-content { width: min(1360px, 88%); gap: clamp(40px, 5vw, 96px); }
.hero-left { max-width: 660px; }
.hero-right { max-width: 540px; }
.faction-cards-wrap { position: relative; max-width: 1120px; margin: 0 auto; padding: 0 20px; }
.faction-cards { max-width: none; padding: 0; gap: 28px; }
.why-choose-us-content,
.join-us-content { max-width: 1240px; }

/* 5) 阵营 VS 能量徽章：两套海报之间的视觉锚点 */
.faction-vs {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 58px;
  height: 58px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(10, 17, 32, 0.92);
  border: 1px solid color-mix(in srgb, var(--brand) 55%, #f6c453);
  box-shadow: 0 0 0 6px color-mix(in srgb, var(--brand) 12%, transparent),
    0 0 32px color-mix(in srgb, var(--brand) 40%, transparent);
  z-index: 5;
  pointer-events: none;
}
.faction-vs::before {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  box-shadow: 0 0 0 12px color-mix(in srgb, var(--brand) 4%, transparent), 0 0 40px var(--xq-glow);
  animation: xq-vs-breathe 3s ease-in-out infinite;
}
.faction-vs span {
  font-size: 15px;
  font-weight: 900;
  letter-spacing: 1px;
  background: linear-gradient(120deg, #fbbf24, #6ee7b7, #c4b5fd);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}
@keyframes xq-vs-breathe {
  0%, 100% { opacity: 0; }
  50% { opacity: 1; }
}

/* 6) 卡片光标追踪霓虹描边：沿鼠标位置点亮边缘（比整片光斑更精致） */
.tilt-card::before {
  content: '';
  position: absolute;
  inset: -1px;
  border-radius: inherit;
  padding: 1px;
  background: radial-gradient(240px circle at var(--mx) var(--my),
    color-mix(in srgb, var(--brand) 85%, #22d3ee), transparent 70%);
  -webkit-mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  -webkit-mask-composite: xor;
  mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  mask-composite: exclude;
  opacity: 0;
  transition: opacity 0.3s ease;
  pointer-events: none;
  z-index: 6;
}
.tilt-card:hover::before { opacity: 1; }
.tilt-card::after { opacity: 0.35; }
.tilt-card:hover::after { opacity: 0.85; }

/* 7) 卡片内部细节：图标底座 + 分割线，提升精致度 */
.why-card { padding: 34px 26px 30px; }
.why-card-icon { box-shadow: 0 8px 20px color-mix(in srgb, currentColor 14%, transparent); }
.why-card-title { position: relative; }
/* 步骤卡：序号徽章跨在卡片上沿，必须允许溢出，否则会被裁成半圆 */
.join-step { padding: 36px 20px 26px; overflow: visible; }
.join-step-number {
  top: -16px;
  z-index: 8;
  border: 3px solid var(--surface);
  box-shadow: 0 6px 18px var(--xq-glow), 0 0 0 1px color-mix(in srgb, var(--brand) 30%, transparent);
}
.join-step-icon { box-shadow: 0 8px 20px color-mix(in srgb, var(--brand) 14%, transparent); }

/* 按钮图标：统一 Font Awesome 矢量图标，替代彩色 emoji（跨平台观感一致） */
.btn-label {
  display: inline-flex;
  align-items: center;
  gap: 9px;
}
.btn-label i { font-size: 15px; line-height: 1; }
.faction-beta-btn i,
.forum-link i { margin-right: 6px; font-size: 14px; }
.forum-link i { margin-right: 0; margin-left: 6px; }

/* 8) 首页社区帖子卡片沿用论坛 PostCard 的主题令牌与交互。 */

@media (max-width: 768px) {
  .faction-banner-wrap { padding: 10px 0 8px; }
  .faction-banner { width: 100%; border-radius: 0; }
  .home-hero { padding-top: 44px; }
  .hero-content { width: 90%; }
  .faction-showcase,
  .why-choose-us,
  .join-us,
  .server-address { padding: 44px 0; }
  .faction-vs { width: 44px; height: 44px; }
  .faction-vs span { font-size: 12px; }
  .player-forum-showcase { padding: 6px; border-radius: 14px; margin-top: 22px; }
  .tilt-card::before { display: none; }
  .tilt-card::after { display: none; }
}
</style>