import {resolve} from 'node:path'
import {build} from '../web/node_modules/vite/dist/node/index.js'
import vue from '../web/node_modules/@vitejs/plugin-vue/dist/index.mjs'

const root=resolve(import.meta.dirname,'../web')
const edge=resolve(import.meta.dirname,'Conveyor.vue').replaceAll('\\','/')
const install={
  name:'conveyor-console',enforce:'pre',
  transform(text,id){
    if(!id.replaceAll('\\','/').endsWith('/src/views/Admin.vue')) return
    function insert(find,value){
      if(!text.includes(find)) throw Error('Admin.vue integration point missing: '+find)
      text=text.replace(find,value)
    }
    insert('<script setup>',"<script setup>\nimport Conveyor from '"+edge+"';")
    insert('const pages={',"const pages={conveyor:{title:'컨베이어 검수',description:'라즈베리파이 독립 장비 상태와 단발 시험 결과를 확인합니다.'},")
    insert('</nav>',"<button class=\"sidebar-link\" :class=\"{selected:activeSection==='conveyor'}\" @click=\"jump('conveyor')\"><ScanLine :size=\"18\"/> 컨베이어 검수</button></nav>")
    insert('<section class="admin-heading">',"<Conveyor v-if=\"activeSection==='conveyor'\"/><template v-else><section class=\"admin-heading\">")
    insert('</main>','</template></main>')
    insert(":'서버 확인 필요'",":'매장 서버 5250 연결 대기'")
    return text
  }
}
await build({root,configFile:false,plugins:[install,vue()],
  resolve:{alias:{vue:resolve(root,'node_modules/vue/dist/vue.runtime.esm-bundler.js')}},
  build:{outDir:resolve(import.meta.dirname,'runtime/admin'),emptyOutDir:true}})
