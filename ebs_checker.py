"""
EBS volume checker for identifying unused and idle volumes.
"""

import os
import logging
from typing import Dict, List, Any, Optional
import boto3
from botocore.exceptions import ClientError, BotoCoreError
from cloudwatch_utils import CloudWatchUtils


class EBSChecker:
    """Checker for EBS volumes."""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.ec2_clients = {}
        self.cloudwatch_utils = CloudWatchUtils()
        
        # Configuration
        self.idle_days = int(os.getenv('IDLE_DAYS', '7'))  # 7 days for idle check
        
        # Cost estimates (per GB-month, USD)
        self.volume_costs = {
            'gp2': 0.10,  # General Purpose SSD
            'gp3': 0.08,  # General Purpose SSD v3
            'io1': 0.125,  # Provisioned IOPS SSD
            'io2': 0.125,  # Provisioned IOPS SSD v2
            'st1': 0.045,  # Throughput Optimized HDD
            'sc1': 0.025,  # Cold HDD
            'standard': 0.05,  # Magnetic (deprecated)
        }
    
    def _get_ec2_client(self, region: str):
        """Get or create EC2 client for specified region."""
        if region not in self.ec2_clients:
            self.ec2_clients[region] = boto3.client('ec2', region_name=region)
        return self.ec2_clients[region]
    
    def _get_volume_cost(self, volume_type: str, size_gb: int) -> float:
        """Get estimated monthly cost for volume."""
        cost_per_gb = self.volume_costs.get(volume_type, 0.10)  # Default to gp2 pricing
        return cost_per_gb * size_gb
    
    def _should_ignore_volume(self, tags: List[Dict[str, str]]) -> bool:
        """Check if volume should be ignored based on tags."""
        if not tags:
            return False
            
        tag_dict = {tag['Key'].lower(): tag['Value'].lower() for tag in tags}
        
        # Ignore volumes with specific tags
        ignore_tags = os.getenv('IGNORE_TAGS', 'production,critical,do-not-delete').split(',')
        
        for ignore_tag in ignore_tags:
            ignore_tag = ignore_tag.strip().lower()
            for key, value in tag_dict.items():
                if ignore_tag in key or ignore_tag in value:
                    return True
        
        return False
    
    def check_volumes(self, region: str) -> List[Dict[str, Any]]:
        """
        Check all EBS volumes in the specified region.
        
        Args:
            region: AWS region to check
            
        Returns:
            List of dictionaries containing volume analysis results
        """
        try:
            client = self._get_ec2_client(region)
            
            # Get all volumes
            response = client.describe_volumes()
            
            results = []
            
            for volume in response['Volumes']:
                result = self._analyze_volume(volume, region)
                if result:
                    results.append(result)
            
            self.logger.info(f"Analyzed {len(results)} EBS volumes in {region}")
            return results
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error checking EBS volumes in {region}: {str(e)}")
            return []
    
    def _analyze_volume(self, volume: Dict[str, Any], region: str) -> Optional[Dict[str, Any]]:
        """Analyze a single EBS volume."""
        volume_id = volume['VolumeId']
        volume_type = volume.get('VolumeType', 'gp2')
        size_gb = volume['Size']
        state = volume['State']
        tags = volume.get('Tags', [])
        
        # Check if volume should be ignored
        if self._should_ignore_volume(tags):
            self.logger.debug(f"Ignoring volume {volume_id} due to tags")
            return None
        
        result = {
            'resource_id': volume_id,
            'resource_type': 'ebs_volume',
            'region': region,
            'volume_type': volume_type,
            'size_gb': size_gb,
            'state': state,
            'tags': {tag['Key']: tag['Value'] for tag in tags},
            'create_time': volume['CreateTime'].isoformat(),
            'status': 'active',
            'reason': '',
            'estimated_monthly_cost': 0.0,
            'metrics': {},
            'attached_to': None
        }
        
        # Calculate estimated monthly cost
        result['estimated_monthly_cost'] = self._get_volume_cost(volume_type, size_gb)
        
        # Check attachment status
        attachments = volume.get('Attachments', [])
        if attachments:
            attachment = attachments[0]
            result['attached_to'] = attachment['InstanceId']
            result['attachment_device'] = attachment['Device']
            result['attach_time'] = attachment['AttachTime'].isoformat() if attachment.get('AttachTime') else None
            
            # Check if attached instance is running
            try:
                client = self._get_ec2_client(region)
                instance_response = client.describe_instances(InstanceIds=[attachment['InstanceId']])
                
                if instance_response['Reservations']:
                    instance_state = instance_response['Reservations'][0]['Instances'][0]['State']['Name']
                    
                    if instance_state == 'stopped':
                        result['status'] = 'unused'
                        result['reason'] = f'Volume attached to stopped instance {attachment["InstanceId"]}'
                        return result
                    elif instance_state == 'terminated':
                        result['status'] = 'unused'
                        result['reason'] = f'Volume attached to terminated instance {attachment["InstanceId"]}'
                        return result
            
            except (ClientError, BotoCoreError) as e:
                self.logger.warning(f"Could not check instance state for volume {volume_id}: {str(e)}")
        
        else:
            # Unattached volume
            result['status'] = 'unused'
            result['reason'] = 'Volume is not attached to any instance'
            return result
        
        # For attached volumes to running instances, check I/O activity
        if result['attached_to'] and state == 'in-use':
            volume_metrics = self.cloudwatch_utils.get_volume_metrics(volume_id, region, self.idle_days)
            result['metrics'] = volume_metrics
            
            if volume_metrics.get('error'):
                result['status'] = 'underutilized'
                result['reason'] = f'Unable to get volume metrics: {volume_metrics["error"]}'
            elif (volume_metrics.get('volumereadops', 0) == 0 and 
                  volume_metrics.get('volumewriteops', 0) == 0):
                result['status'] = 'underutilized'
                result['reason'] = 'No I/O activity detected in the last 7 days'
            else:
                result['status'] = 'active'
                result['reason'] = f'Active volume with I/O operations'
        
        return result
    
    def get_volume_details(self, volume_id: str, region: str) -> Optional[Dict[str, Any]]:
        """Get detailed information about a specific volume."""
        try:
            client = self._get_ec2_client(region)
            
            response = client.describe_volumes(VolumeIds=[volume_id])
            
            if not response['Volumes']:
                return None
            
            volume = response['Volumes'][0]
            return self._analyze_volume(volume, region)
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error getting details for volume {volume_id}: {str(e)}")
            return None
    
    def delete_unused_volumes(self, region: str, dry_run: bool = True) -> List[str]:
        """
        Delete unused volumes (for automated cleanup).
        
        Args:
            region: AWS region
            dry_run: If True, only report what would be deleted
            
        Returns:
            List of volume IDs that would be/were deleted
        """
        volumes = self.check_volumes(region)
        deleted_volumes = []
        
        for volume in volumes:
            if volume['status'] == 'unused' and not volume['attached_to']:
                volume_id = volume['resource_id']
                
                if dry_run:
                    self.logger.info(f"DRY RUN: Would delete volume {volume_id}")
                    deleted_volumes.append(volume_id)
                else:
                    try:
                        client = self._get_ec2_client(region)
                        client.delete_volume(VolumeId=volume_id)
                        self.logger.info(f"Deleted volume {volume_id}")
                        deleted_volumes.append(volume_id)
                    except (ClientError, BotoCoreError) as e:
                        self.logger.error(f"Failed to delete volume {volume_id}: {str(e)}")
        
        return deleted_volumes
    
    def create_volume_snapshots(self, region: str, dry_run: bool = True) -> List[str]:
        """
        Create snapshots of volumes before deletion (optional safety measure).
        
        Args:
            region: AWS region
            dry_run: If True, only report what would be snapshotted
            
        Returns:
            List of snapshot IDs created
        """
        volumes = self.check_volumes(region)
        snapshots = []
        
        for volume in volumes:
            if volume['status'] in ['unused', 'underutilized']:
                volume_id = volume['resource_id']
                
                if dry_run:
                    self.logger.info(f"DRY RUN: Would create snapshot for volume {volume_id}")
                    snapshots.append(f"snapshot-{volume_id}")
                else:
                    try:
                        client = self._get_ec2_client(region)
                        timestamp = volume_id.replace('vol-', '')[:8]
                        snapshot_desc = f"Automated backup before cleanup - {volume_id}"
                        
                        response = client.create_snapshot(
                            VolumeId=volume_id,
                            Description=snapshot_desc,
                            TagSpecifications=[
                                {
                                    'ResourceType': 'snapshot',
                                    'Tags': [
                                        {
                                            'Key': 'CreatedBy',
                                            'Value': 'AWSResourceTracker'
                                        },
                                        {
                                            'Key': 'OriginalVolume',
                                            'Value': volume_id
                                        }
                                    ]
                                }
                            ]
                        )
                        
                        snapshot_id = response['SnapshotId']
                        self.logger.info(f"Created snapshot {snapshot_id} for volume {volume_id}")
                        snapshots.append(snapshot_id)
                        
                    except (ClientError, BotoCoreError) as e:
                        self.logger.error(f"Failed to create snapshot for volume {volume_id}: {str(e)}")
        
        return snapshots
