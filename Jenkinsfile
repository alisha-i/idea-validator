// Guide 8.2 - delivery pipeline: runs after merge to main (SCM polling) and nightly (full evaluation).
// Any failing stage stops the pipeline: nothing is deployed. Target: the local minikube cluster (scripts/k8s.ps1).
pipeline {
  agent any
  triggers {
    pollSCM('H/2 * * * *')   // a GitHub webhook cannot reach Jenkins on a laptop
    cron('H 2 * * *')        // nightly evaluation
  }
  options { timestamps(); disableConcurrentBuilds(); timeout(time: 120, unit: 'MINUTES') }
  environment {
    REGISTRY      = 'localhost:5001'                         // image name prefix used by the manifests
    MINIKUBE_NODE = 'idea-validator'                         // minikube node container (docker driver)
    OVERLAY       = 'k8s/overlays/minikube'
    WITH_MODELS   = '0'                                      // light images for a laptop cluster (hash embedder)
    KUBECONFIG    = credentials('kubeconfig-idea-validator') // Jenkins credential, never in the repo
  }
  stages {
    stage('Checkout') {
      steps {
        checkout scm
        script { env.TAG = sh(script: 'git rev-parse --short=7 HEAD', returnStdout: true).trim() }
        echo "Building ${env.TAG}"
      }
    }
    stage('Quick tests') {
      steps {
        sh '''
          python3 -m venv .ci && . .ci/bin/activate
          # only what the verdict tests and the smoke test need (~5 MB): the laptop's Docker network is slow
          pip install --prefer-binary --retries 10 --timeout 120 --resume-retries 5 -e libs/contracts fastapi==0.115.6 pydantic==2.10.4 pyyaml==6.0.2 prometheus-client==0.21.1 pytest==8.3.4 hypothesis==6.123.2 httpx==0.28.1
          cd services/verdict && python -m pytest -q
        '''
      }
    }
    stage('Build + tag (commit SHA)') {
      steps { sh 'PUSH=0 MINIKUBE_NODE= bash scripts/build_images.sh $TAG' }
    }
    stage('Push (load into the cluster)') {
      // no registry on a laptop: images go straight into the minikube node's image store, tagged by SHA
      steps { sh 'for i in gateway orchestrator verdict scorer tools scouts kb analyst ideation validators critic agentops ingestion evaluation ui; do docker save $REGISTRY/$i:$TAG | docker exec -i $MINIKUBE_NODE docker load; done' }
    }
    stage('Deploy to test cluster') {
      steps { sh '. .ci/bin/activate && bash scripts/deploy.sh $TAG' }
    }
    stage('Smoke test') {
      steps {
        sh '''
          . .ci/bin/activate
          kubectl -n idea-validator port-forward svc/gateway 18000:8000 > pf.log 2>&1 &
          PF=$!; sleep 5
          rc=0; python scripts/smoke_test.py --api http://localhost:18000 || rc=$?
          kill $PF || true
          exit $rc
        '''
      }
    }
    stage('Nightly evaluation') {
      when { triggeredBy 'TimerTrigger' }
      steps { sh 'bash scripts/check_eval.sh $TAG' }   // fails the build on a regression vs eval/baseline_eval.json
    }
  }
  post {
    success { echo "Deployed ${env.TAG}" }
    failure { echo 'Pipeline failed, nothing promoted. Roll back with: kubectl -n idea-validator rollout undo deploy/<name>' }
  }
}
