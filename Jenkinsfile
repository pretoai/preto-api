pipeline {
  agent any

  environment {
    AWS_REGION   = 'us-east-1'
    ECR_REGISTRY = '943418192494.dkr.ecr.us-east-1.amazonaws.com'
    ECR_REPO     = 'preto-api'
    ECS_CLUSTER  = 'preto-prod-cluster'
    IMAGE_TAG    = "${BUILD_NUMBER}"
    SERVICE_NAME = 'preto-api'
    SLACK_CHANNEL = '#jenkins-build'
  }

  options {
    buildDiscarder(logRotator(numToKeepStr: '20'))
    timeout(time: 30, unit: 'MINUTES')
    ansiColor('xterm')
    timestamps()
  }

  stages {
    stage('Notify Start') {
      steps {
        slackSend(
          channel: env.SLACK_CHANNEL,
          tokenCredentialId: 'slack-jenkins',
          botUser: true,
          color: '#439FE0',
          message: ":rocket: *Build Started* — `${SERVICE_NAME}` #${BUILD_NUMBER}\n" +
                   ">*Triggered by:* ${currentBuild.getBuildCauses()[0].shortDescription}\n" +
                   ">*Branch:* ${env.GIT_BRANCH ?: 'N/A'}\n" +
                   ">*When:* ${new Date().format('yyyy-MM-dd HH:mm:ss z')}\n" +
                   ">*Build:* <${BUILD_URL}|View in Jenkins>"
        )
      }
    }

    stage('Lint & Typecheck') {
      steps {
        sh '''
          export PATH=$PATH:/var/lib/jenkins/.local/bin
          cd preto-api 2>/dev/null || true
          uv python install 3.12
          uv sync --extra dev --python 3.12
          uvx ruff check . || echo "Lint warnings (non-blocking)"
          uv run --with mypy mypy app --ignore-missing-imports || echo "Type check warnings (non-blocking)"
        '''
      }
    }

    stage('Test') {
      steps {
        sh '''
          export PATH=$PATH:/var/lib/jenkins/.local/bin

          # Start Postgres and Redis for integration tests
          docker run -d --name test-postgres-${BUILD_NUMBER} \
            -e POSTGRES_USER=preto \
            -e POSTGRES_PASSWORD=preto \
            -e POSTGRES_DB=preto_test \
            -p 5433:5432 \
            postgres:15-alpine

          docker run -d --name test-redis-${BUILD_NUMBER} \
            -p 6380:6379 \
            redis:7-alpine

          # Wait for services
          sleep 5

          cd preto-api 2>/dev/null || true
          uv python install 3.12

          export DATABASE_URL="postgresql+asyncpg://preto:preto@localhost:5433/preto_test"
          export REDIS_URL="redis://localhost:6380/0"
          export SECRET_KEY="test-secret-key-for-ci-only-32ch"
          export JWT_SECRET_KEY="test-jwt-secret-key-for-ci-32ch!"
          export AES_ENCRYPTION_KEY="test-aes-encryption-key-32chars!"

          uv sync --extra dev --python 3.12
          uv run --python 3.12 alembic upgrade head

          echo "=== Running unit tests ==="
          uv run --python 3.12 pytest tests/unit/ tests/test_health.py \
            -v --tb=short -x --timeout=60

          echo "=== Running integration tests ==="
          uv run --python 3.12 pytest tests/integration/ \
            -v --tb=short -x --timeout=60
        '''
      }
      post {
        always {
          sh '''
            docker rm -f test-postgres-${BUILD_NUMBER} test-redis-${BUILD_NUMBER} || true
          '''
        }
      }
    }

    stage('Build & Push ECR') {
      steps {
        sh '''
          aws ecr get-login-password --region $AWS_REGION | \
            docker login --username AWS --password-stdin $ECR_REGISTRY

          docker build -t $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG .
          docker push $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG

          docker tag $ECR_REGISTRY/$ECR_REPO:$IMAGE_TAG $ECR_REGISTRY/$ECR_REPO:latest
          docker push $ECR_REGISTRY/$ECR_REPO:latest
        '''
      }
    }

    stage('Deploy ECS') {
      steps {
        sh '''
          for SERVICE in preto-prod-api preto-prod-worker preto-prod-beat; do
            echo "Restarting $SERVICE..."
            aws ecs update-service \
              --cluster $ECS_CLUSTER \
              --service $SERVICE \
              --force-new-deployment \
              --region $AWS_REGION \
              --query 'service.serviceName' \
              --output text
          done

          echo "Waiting for preto-prod-api to stabilize..."
          aws ecs wait services-stable \
            --cluster $ECS_CLUSTER \
            --services preto-prod-api \
            --region $AWS_REGION
        '''
      }
    }
  }

  post {
    success {
      slackSend(
        channel: env.SLACK_CHANNEL,
        tokenCredentialId: 'slack-jenkins',
        botUser: true,
        color: 'good',
        message: ":white_check_mark: *Build Succeeded* — `${SERVICE_NAME}` #${BUILD_NUMBER}\n" +
                 ">*Triggered by:* ${currentBuild.getBuildCauses()[0].shortDescription}\n" +
                 ">*Branch:* ${env.GIT_BRANCH ?: 'N/A'}\n" +
                 ">*Duration:* ${currentBuild.durationString.replace(' and counting', '')}\n" +
                 ">*When:* ${new Date().format('yyyy-MM-dd HH:mm:ss z')}\n" +
                 ">*Build:* <${BUILD_URL}|View in Jenkins>"
      )
    }
    failure {
      slackSend(
        channel: env.SLACK_CHANNEL,
        tokenCredentialId: 'slack-jenkins',
        botUser: true,
        color: 'danger',
        message: ":x: *Build Failed* — `${SERVICE_NAME}` #${BUILD_NUMBER}\n" +
                 ">*Triggered by:* ${currentBuild.getBuildCauses()[0].shortDescription}\n" +
                 ">*Failed stage:* ${env.STAGE_NAME}\n" +
                 ">*Branch:* ${env.GIT_BRANCH ?: 'N/A'}\n" +
                 ">*Duration:* ${currentBuild.durationString.replace(' and counting', '')}\n" +
                 ">*When:* ${new Date().format('yyyy-MM-dd HH:mm:ss z')}\n" +
                 ">*Build:* <${BUILD_URL}console|View Console Log>"
      )
    }
    cleanup {
      sh 'docker image prune -f --filter "until=24h" || true'
    }
  }
}
